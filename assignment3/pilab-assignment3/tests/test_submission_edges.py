"""Submission-boundary regressions for final-state checks and independent capabilities."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from check_live import check_children, check_train
from pilab_support.messages import ToolCall
from test_mcp_contract import Service

from pilab.app import AppConfig, create_agent
from pilab.core.harness import Delivery, explicit_scope
from pilab.tools.filesystem import FindTool, ReadTool, SearchTool


class Edges(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def delivery(self, command, **options):
        d = Delivery(self.root, "Change only app.txt.")
        d.register(["app.txt"], [dict(command=command, **options)])
        return d

    def test_scope_multiline_and_extensionless(self):
        self.assertEqual(
            explicit_scope("Allowed files:\n- ./lib/a.py\n- Makefile\nRun tests."), {"lib/a.py", "Makefile"}
        )
        self.assertEqual(
            explicit_scope('Change only "my notes.txt" and ./README. Run it.'), {"my notes.txt", "README"}
        )

    def test_direct_edits_respect_declared_paths(self):
        p = self.root / "other.txt"
        p.write_text("original")
        agent = create_agent(AppConfig(self.root, "unused"))
        self.addCleanup(agent.close)
        agent.mode = "workspace"
        agent.delivery = Delivery(self.root, "Edit only app.py.")
        result = agent.execute_tool(
            ToolCall(id="w", name="write", arguments={"path": p.name, "content": "new"})
        )
        if agent.delivery.tmp:
            agent.delivery.tmp.cleanup()
        self.assertTrue(result.is_error)
        self.assertEqual(p.read_text(), "original")

    def test_extra_blank_lines_fail_stdout_assertion(self):
        d = self.delivery("printf '6\\n\\n'", expected_stdout="6")
        self.assertFalse(d.finish(True)["accepted"])

    def test_large_unchanged_output_passes_without_unbounded_capture(self):
        d = self.delivery("yes line | head -n 5000", preserve_output=True)
        report = d.finish(True)
        self.assertTrue(report["checks"][0]["truncated"])
        self.assertTrue(report["accepted"])

    def test_binary_output_change_is_detected(self):
        p = self.root / "app.txt"
        p.write_bytes(b"\xff")
        d = self.delivery("cat app.txt", preserve_output=True)
        p.write_bytes(b"\xfe")
        self.assertFalse(d.finish(True)["accepted"])

    def test_internal_absolute_link_uses_original_fixture(self):
        p = self.root / "app.txt"
        p.write_text("original")
        (self.root / "linked").symlink_to(p)
        d = self.delivery("cat linked", preserve_output=True)
        p.write_text("changed")
        report = d.finish(True)
        self.assertFalse(report["accepted"])
        self.assertEqual(report["changes"], {"app.txt": "modified"})
        self.assertEqual(report["checks"][0]["original"]["stdout"], "original")

    def test_custom_environment_is_excluded(self):
        env = self.root / "course-runtime"
        env.mkdir()
        (env / "pyvenv.cfg").write_text("version = 3.12")
        d = self.delivery("true")
        (env / "cache.txt").write_text("runtime")
        self.assertEqual(d.finish(True)["changes"], {})
        self.assertEqual(json.loads(FindTool(self.root).invoke({"pattern": "*.txt"}).content)["matches"], [])

    def test_matching_text_visible_late_in_line(self):
        (self.root / "long.txt").write_text("x" * 4000 + "find me")
        row = json.loads(SearchTool(self.root).invoke({"query": "find me"}).content)["matches"][0]
        self.assertTrue(row["line_truncated"])
        self.assertIn("find me", row["text"])
        self.assertLessEqual(len(row["text"]), 1000)

    def test_read_uses_physical_lines_and_retains_crlf(self):
        (self.root / "page.txt").write_bytes(b"a\x0bb\r\nc\n")
        row = json.loads(ReadTool(self.root).invoke({"path": "page.txt", "limit": 1}).content)
        self.assertEqual((row["content"], row["next_offset"], row["total_lines"]), ("a\x0bb\r\n", 2, 2))

    def test_optional_catalog_failure_preserves_other_capabilities(self):
        class MissingResources(Service):
            async def list_resources(self):
                raise RuntimeError("resource catalog offline")

        with patch("pilab.tools.mcp.Client", MissingResources):
            agent = create_agent(AppConfig(self.root, "unused", mcp_url="http://localhost/course"))
            self.addCleanup(agent.close)
            self.assertIn("mcp_read", agent.tools)
            self.assertIn("get_prompt", agent.tools)
            self.assertNotIn("read_resource", agent.tools)
            self.assertIn("resource", agent.system_prompt.lower())

    def test_child_cannot_accept_steering_after_last_turn_is_dispatched(self):
        from test_assignment3 import ReaderFixture

        agent = create_agent(AppConfig(self.root, "unused"), backend=ReaderFixture())
        self.addCleanup(agent.close)
        agent.children.turns = 1
        key = agent.children.spawn("ask")
        self.assertEqual(agent.children.result(key, True)["status"], "waiting_for_parent")
        with self.assertRaises(ValueError):
            agent.children.steer(key, "needs another turn")
        agent.children.send(key, "source.py")
        self.assertEqual(agent.children.result(key, True)["status"], "failed")

    def test_two_readers_must_supply_distinct_successful_evidence(self):
        ids = ["reader_a", "reader_b"]
        directory = self.root / ".pilab/children"
        directory.mkdir(parents=True)
        calls = []
        for key in ids:
            calls.append(
                (
                    {"arguments": {"tools": ["read"]}},
                    {"name": "spawn_subagent", "is_error": False, "content": key},
                )
            )
            calls.append(
                (
                    {},
                    {
                        "name": "get_subagent_result",
                        "is_error": False,
                        "content": json.dumps({"agent_id": key, "status": "completed"}),
                    },
                )
            )
            requested = (
                [{"name": "read", "id": p, "arguments": {"path": p}} for p in ("task_store.py", "tasks.json")]
                if key == ids[0]
                else []
            )
            (directory / (key + ".jsonl")).write_text(json.dumps({"response": {"tool_calls": requested}}))
        with self.assertRaises(AssertionError):
            check_children(self.root, calls, "load_tasks and Write outline")

    def test_direct_seat_count_uses_the_structured_field(self):
        call = {"name": "ticket_status", "arguments": {"train_id": "G1003"}}
        observation = {
            "is_error": False,
            "content": json.dumps(
                {"data": {"train_id": "G1003", "second_class_remaining": 3, "platform": 12}}
            ),
        }
        with self.assertRaises(AssertionError):
            check_train("direct-G1003", [(call, observation)], "12 seats")

    def test_failed_registered_check_is_reported_before_final_delivery(self):
        from check_agent import ScriptedBackend, answer, calls

        (self.root / "app.txt").write_text("old\n")
        bad = {"command": "set -e; (exit 2); echo OK", "expected_stdout": "OK"}
        corrected = {"command": "(exit 2); test $? -eq 2 && cat app.txt", "expected_stdout": "new"}
        backend = ScriptedBackend(
            calls(
                ("contract", "register_checks", {"allowed_paths": ["app.txt"], "checks": [bad]}),
                ("update", "write", {"path": "app.txt", "content": "new\n"}),
            ),
            answer("Ready for verification."),
            calls(("repaired", "register_checks", {"allowed_paths": ["app.txt"], "checks": [corrected]})),
            answer("Updated text verified."),
        )
        agent = create_agent(AppConfig(self.root, "unused"), backend=backend)
        self.addCleanup(agent.close)
        result = agent.run("Change only app.txt. Update its content and verify.")
        self.assertEqual(result.status, "complete")
        feedback = [m.content for m in agent.messages if m.role == "user" and bad["command"] in m.content]
        self.assertEqual(len(feedback), 1)
        record = json.loads((self.root / ".pilab/delivery.json").read_text())
        self.assertTrue(record["accepted"])
        self.assertEqual(record["checks"][0]["command"], corrected["command"])
