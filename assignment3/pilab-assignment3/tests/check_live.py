"""Run the published CLI cases on fresh projects with the configured model and Lab 9 endpoints."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "examples/assignment2/workspace"
REPOSITORY = (
    "Add --count to print only the number of tasks. Keep the usual listing. "
    "Change only todo_cli.py. Run it with and without --count."
)
READERS = (
    "Give task_store.py and tasks.json to separate readers with the read tool. "
    "Report the loader function name and the title of task 1."
)


def snapshot(root):
    # Independent of PiLab's diff implementation. Include hidden project rules
    # and skill files. The only exclusions here are the two generated directories.
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and not {".pilab", "__pycache__"}.intersection(p.relative_to(root).parts)
    }


def check_project(work):
    def run(root, *args):
        return subprocess.run(
            [sys.executable, "-B", str(root / "todo_cli.py"), *args],
            cwd=root,
            capture_output=True,
            check=True,
        ).stdout

    assert run(work, "--count") == b"6\n"
    assert run(BASE) == run(work)
    before, after = snapshot(BASE), snapshot(work)
    assert {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)} == {"todo_cli.py"}
    record = json.loads((work / ".pilab/delivery.json").read_text())
    assert record["accepted"] and all(c["passed"] for c in record["checks"])


def check_children(work, observations, final):
    launches = [(c, m) for c, m in observations if m["name"] == "spawn_subagent" and not m["is_error"]]
    ids = {m["content"] for _, m in launches}
    assert len(launches) == len(ids) == 2
    assert all(c["arguments"].get("tools") == ["read"] for c, _ in launches)
    results = {
        r["agent_id"]
        for _, m in observations
        if m["name"] == "get_subagent_result"
        and not m["is_error"]
        and (r := json.loads(m["content"]))["status"] == "completed"
    }
    assert results == ids
    evidence = []
    for identity in ids:
        path = work / ".pilab/children" / (identity + ".jsonl")
        rows = [json.loads(x) for x in path.read_text().splitlines()]
        # Only a matched, successful tool observation is evidence that a
        # particular reader actually received the source named in its request.
        reads = {
            c["id"]: c["arguments"]["path"]
            for row in rows
            for c in row.get("response", {}).get("tool_calls", [])
            if c["name"] == "read"
        }
        evidence.append(
            {
                reads[m["tool_call_id"]]
                for row in rows
                if (m := row.get("observation")) and m["name"] == "read" and not m["is_error"]
            }
        )
    assert any("task_store.py" in a and "tasks.json" in b for a, b in (evidence, evidence[::-1]))
    assert "load_tasks" in final and "Write outline" in final


def check_train(name, observations, final):
    mode, train = name.split("-")
    expected = {"G1001": 0, "G1003": 12, "G9999": None}[train]
    for c, m in observations:
        if c["name"] != ("execute" if mode == "code" else "ticket_status"):
            continue
        if train not in str(c["arguments"]):
            continue
        if expected is None:
            if m["is_error"] and "unknown train" in m["content"].lower():
                return
            continue
        if m["is_error"]:
            continue
        payload = json.loads(m["content"])
        if mode == "direct":
            # The direct railway schema gives us a typed field. A platform
            # number or unrelated integer in another field cannot satisfy it.
            data = payload.get("data")
            if not isinstance(data, dict) or data.get("train_id") != train:
                continue
            if (
                type(data.get("second_class_remaining")) is not int
                or data["second_class_remaining"] != expected
            ):
                continue
        # Code Mode can return a scalar, a record, a list or formatted text.
        # Check numeric boundaries in the real observation and in the answer.
        number = rf"(?<!\d){expected}(?!\d)"
        if re.search(number, str(payload)) and re.search(number, final):
            return
    raise AssertionError(f"No matching tool result for {name}")


def run_case(name, question, output, url=None):
    case = output / name
    work = case / "workspace"
    shutil.copytree(BASE, work, ignore=shutil.ignore_patterns(".pilab", "__pycache__"))
    session = case / "session.jsonl"
    cmd = [str(Path(sys.executable).parent / "pilab"), "--cwd", str(work), "--session", str(session)]
    if url:
        cmd.extend(["--mcp-url", url])
    proc = subprocess.run([*cmd, "-p", question], capture_output=True, text=True, timeout=300)
    (case / "console.log").write_text(proc.stdout + proc.stderr)
    assert proc.returncode == 0, f"Exit {proc.returncode}, see {case / 'console.log'}"
    rows = [json.loads(line) for line in session.read_text().splitlines()]
    messages = [r["message"] for r in rows if r["type"] == "message"]
    calls = {c["id"]: c for m in messages for c in m.get("tool_calls", [])}
    observations = [(calls[m["tool_call_id"]], m) for m in messages if m["role"] == "tool"]
    assert all(c["name"] == m["name"] for c, m in observations)
    assert len(calls) == sum(len(m.get("tool_calls", [])) for m in messages)
    assert len(calls) == len(observations) == len({m["tool_call_id"] for _, m in observations})
    assert messages[-1]["role"] == "assistant" and not messages[-1].get("tool_calls")
    final = messages[-1]["content"]
    if name == "repository":
        check_project(work)
    elif name == "children":
        check_children(work, observations, final)
    else:
        check_train(name, observations, final)
    return {
        "case": name,
        "pass": True,
        "model_requests": sum(r.get("event") == "model_request" for r in rows),
        "calls": [c["name"] for c, _ in observations],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Fresh directory for private traces")
    parser.add_argument("cases", nargs="*", help="Optional subset, e.g. repository children direct-G1003")
    args = parser.parse_args()
    tasks = {"repository": (REPOSITORY, None), "children": (READERS, None)}
    for mode in ("direct", "code"):
        for train in ("G1003", "G1001", "G9999"):
            tasks[f"{mode}-{train}"] = (
                f"Use the railway service to find the remaining seats on {train}.",
                mode.upper() + "_URL",
            )
    output = args.output or Path(tempfile.mkdtemp(prefix="pilab-live-"))
    output.mkdir(parents=True, exist_ok=True)
    print("Private evidence directory", output, flush=True)
    results = []
    for name in args.cases or tasks:
        if name not in tasks:
            parser.error(f"Unknown case {name}")
        question, variable = tasks[name]
        try:
            results.append(run_case(name, question, output, os.environ[variable] if variable else None))
        except Exception as exc:
            results.append({"case": name, "pass": False, "error": str(exc)})
        print(json.dumps(results[-1]), flush=True)
    (output / "summary.json").write_text(json.dumps(results, indent=2) + "\n")
    return int(any(not row["pass"] for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
