"""Offline adversarial contracts for repository tools, delivery records and child ownership."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from pilab_support.messages import AssistantMessage, ToolCall, ToolMessage

from pilab.app import AppConfig, create_agent
from pilab.core.harness import Delivery
from pilab.tools.filesystem import EditTool, FindTool, ReadTool, SearchTool, WriteTool
from pilab.tools.mcp import RemoteTool
from pilab.tools.shell import BashTool


class ReaderFixture:
    """A deterministic model transport. Only observed messages may shape a reply."""

    def complete(self, messages, tools, system):
        brief = messages[0].content
        observations = [m for m in messages if isinstance(m, ToolMessage)]
        transcript = "\n".join(m.content for m in messages)
        if "sleep" in brief:
            time.sleep(15)
        if brief == "in flight" and len(messages) == 1:
            time.sleep(0.45)
            return AssistantMessage(content="initial answer")
        if brief == "in flight":
            return AssistantMessage(content=messages[-1].content)
        if brief == "exception":
            raise ValueError("fixture failure")
        if brief == "empty":
            return AssistantMessage(content="NO_EVIDENCE: missing source")
        if "again" in messages[-1].content:
            return AssistantMessage(content="remembered " + observations[0].content)
        if observations and brief != "loop":
            return AssistantMessage(content="evidence " + transcript)
        if brief == "ask":
            name, args = "ask_parent", {"question": "Which file?"}
        elif brief == "denied":
            name, args = "write", {"path": "stolen", "content": "bad"}
        else:
            name, args = "read", {"path": "facts.txt"}
        return AssistantMessage(
            tool_calls=[ToolCall(id=uuid4().hex, name=name, arguments=args)], finish_reason="tool_calls"
        )


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.top = Path(d.name)
        self.root = self.top / "source"
        self.root.mkdir()

    def test_path_policy_and_atomic_edits(self):
        file = self.root / "source.py"
        body = b"x = 1\r\ny = 2\r\n"
        file.write_bytes(body)
        file.chmod(0o755)
        outside = self.top / "outside"
        outside.write_text("secret")
        (self.root / "alias").symlink_to(outside)
        for name in ("../outside", "alias", str(file)):
            for tool, kwargs in [
                (ReadTool, {}),
                (WriteTool, {"content": "oops"}),
                (EditTool, {"old_text": "x", "new_text": "z"}),
            ]:
                with self.subTest(tool=tool, path=name):
                    self.assertTrue(tool(self.root).invoke({"path": name, **kwargs}).is_error)
        edit = EditTool(self.root)
        for old, new in [("", "bad"), ("absent", "new"), (" = ", "ambiguous"), ("x = 1", "x = (")]:
            self.assertTrue(edit.invoke(dict(path="source.py", old_text=old, new_text=new)).is_error)
            self.assertEqual(file.read_bytes(), body)
        self.assertTrue(WriteTool(self.root).invoke({"path": "never/made.py", "content": "def ("}).is_error)
        self.assertFalse((self.root / "never").exists())
        self.assertFalse(edit.invoke(dict(path="source.py", old_text="x = 1", new_text="x = 3")).is_error)
        self.assertEqual(file.read_bytes(), body.replace(b"1", b"3"))
        self.assertEqual(file.stat().st_mode & 0o777, 0o755)
        self.assertEqual(outside.read_text(), "secret")

    def test_lookup_and_numbered_pages(self):
        sub = self.root / "sub"
        sub.mkdir()
        (sub / "a.py").write_text("literal[1]\n" * 100)
        (self.root / ".venv").mkdir()
        (self.root / ".venv/hidden.py").write_text("literal[1]")
        find = FindTool(self.root)
        self.assertEqual(json.loads(find.invoke({"pattern": "**/*.py"}).content)["matches"], ["sub/a.py"])
        self.assertTrue(find.invoke({"pattern": "../**"}).is_error)
        result = json.loads(SearchTool(self.root).invoke({"query": "literal[1]"}).content)
        self.assertTrue(result["truncated"])
        self.assertEqual(
            result["matches"][0], dict(path="sub/a.py", line=1, text="literal[1]", line_truncated=False)
        )
        page = json.loads(ReadTool(self.root).invoke({"path": "sub/a.py"}).content)
        self.assertEqual((page["next_offset"], page["lines"][-1]["line"]), (61, 60))

    def test_bash_bounds_timeout_and_streams(self):
        bash = BashTool(self.root)
        result = json.loads(bash.invoke({"command": "yes abc | head -c 20000; echo err >&2; exit 4"}).content)
        self.assertTrue(result["truncated"])
        self.assertEqual((result["exit_code"], result["stderr"]), (4, "err\n"))
        with patch("pilab.tools.shell.TIMEOUT_SECONDS", 0.25):
            result = bash.invoke({"command": "echo early; sleep 5"})
        self.assertTrue(result.is_error)
        self.assertEqual(json.loads(result.content)["stdout"], "early\n")
        self.assertTrue(json.loads(result.content)["timed_out"])

    def test_delivery_tracks_final_state_and_rejects_extras(self):
        p = self.root / "app.py"
        p.write_text("print(1)\n")
        (self.root / "old.bin").write_bytes(b"\xff")
        d = Delivery(self.root, "Change only app.py.")
        d.register(
            ["app.py"],
            [
                {"command": "python3 app.py", "expected_stdout": "2"},
                {"command": "python3 app.py", "preserve_output": True},
            ],
        )
        p.write_text("print(2)\n")
        (self.root / "extra").write_text("unexpected")
        (self.root / "old.bin").unlink()
        (self.root / ".pilab").mkdir()
        report = d.finish(True)
        self.assertFalse(report["accepted"])
        self.assertEqual(report["unexpected_files"], ["extra", "old.bin"])
        self.assertEqual([r["passed"] for r in report["checks"]], [True, False])
        self.assertEqual(report["changes"]["old.bin"], "deleted")
        self.assertIn("+print(2)", report["diff"])

    def test_schema_constraints_survive_discovery(self):
        schema = {
            "type": "object",
            "properties": {"n": {"type": "integer", "minimum": 2}},
            "required": ["n"],
            "additionalProperties": False,
        }
        tool = RemoteTool("unseen", "fixture", schema, None, None)
        self.assertEqual(tool.definition()["function"]["parameters"], schema)
        for bad in [{}, {"n": 0}, {"n": "2"}, {"n": 2, "extra": True}]:
            self.assertIn("MCP unseen", tool.invoke(bad).content)
            self.assertTrue(tool.invoke(bad).is_error)


class ReaderTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        (self.root / "facts.txt").write_text("vessel 27")
        self.agent = create_agent(AppConfig(self.root, "fixture"), backend=ReaderFixture())
        self.addCleanup(self.agent.close)
        self.jobs = self.agent.children

    def test_communication_and_resume_with_private_history(self):
        key = self.jobs.spawn("ask", [])
        waiting = self.jobs.result(key, True)
        self.assertEqual((waiting["status"], waiting["question"]), ("waiting_for_parent", "Which file?"))
        other = self.jobs.spawn("read", ["read"])
        self.assertIn("vessel 27", self.jobs.result(other, True)["summary"])
        self.jobs.steer(key, "include line numbers")
        self.jobs.send(key, "facts.txt")
        done = self.jobs.result(key, True)
        self.assertEqual(done["status"], "completed")
        self.assertIn("include line numbers", done["summary"])
        self.assertIn("facts.txt", done["summary"])
        resumed = self.jobs.resume(other, "again")
        self.assertNotEqual(resumed, other)
        self.assertIn("vessel 27", self.jobs.result(resumed, True)["summary"])
        self.assertEqual(self.agent.messages, [])
        with self.assertRaises(ValueError):
            self.jobs.send(key, "late")

    def test_steer_in_flight_and_close_waiting_child(self):
        key = self.jobs.spawn("in flight")
        trace = self.root / ".pilab/children" / (key + ".jsonl")
        deadline = time.monotonic() + 5
        while not trace.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.jobs.steer(key, "use the updated brief")
        self.assertIn("updated brief", self.jobs.result(key, True)["summary"])
        waiting = self.jobs.spawn("ask")
        self.assertEqual(self.jobs.result(waiting, True)["status"], "waiting_for_parent")
        self.agent.close()
        self.assertEqual(self.jobs.result(waiting, True)["status"], "cancelled")
        path = self.root / ".pilab/children" / (waiting + ".jsonl")
        self.assertEqual(json.loads(path.read_text().splitlines()[-1])["status"], "cancelled")

    def test_dispatch_ownership_and_restrictions(self):
        with self.assertRaises(ValueError):
            self.jobs.spawn("denied", ["write"])
        key = self.jobs.spawn("denied")
        self.assertIn("not permitted", self.jobs.result(key, True)["summary"])
        self.assertFalse((self.root / "stolen").exists())
        other = create_agent(AppConfig(self.root, "other"), backend=ReaderFixture())
        self.addCleanup(other.close)
        with self.assertRaises(ValueError):
            other.children.result(key)
        self.assertEqual(self.jobs.result(self.jobs.spawn("empty"), True)["status"], "no_evidence")

    def test_cancellation_deadline_and_exhaustion(self):
        key = self.jobs.spawn("sleep")
        self.assertEqual(self.jobs.result(key)["status"], "running")
        self.jobs.cancel(key)
        self.assertEqual(self.jobs.result(key, True)["status"], "cancelled")
        self.jobs.seconds = 0.3
        start = time.monotonic()
        self.assertEqual(self.jobs.result(self.jobs.spawn("sleep"), True)["status"], "timed_out")
        self.assertLess(time.monotonic() - start, 2)
        self.jobs.seconds = 8
        self.jobs.turns = 2
        result = self.jobs.result(self.jobs.spawn("loop", ["read"]), True)
        self.assertEqual(result["status"], "failed")
        self.assertIn("2 model turns", result["error"])
        self.assertIn("fixture failure", self.jobs.result(self.jobs.spawn("exception"), True)["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
