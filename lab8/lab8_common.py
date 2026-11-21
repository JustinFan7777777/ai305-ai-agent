import ast
import csv
import difflib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

from openai import OpenAI

ROOT = Path(__file__).resolve().parent
TASK = (
    "Fix CSV export in this task-list repository. Commas, quotation marks, and newlines "
    "in titles must survive a CSV round trip. Keep columns id,title,status and task order. "
    "Keep ordinary CLI output unchanged. Modify only exporters/csv_export.py; you may "
    "create reproduce_export.py to reproduce the issue. Do not change any other file. "
    "Use the Python standard library; do not install packages or access the network. "
    "Read the current code before editing. Run the CLI before and after your change. "
    "Report the change and the checks you actually ran."
)
ALLOWED_CHANGES = {"exporters/csv_export.py", "reproduce_export.py"}
IGNORED = {".git", ".venv", "__pycache__", "node_modules", "build"}


def new_workspace() -> Path:
    run = Path(tempfile.mkdtemp(prefix="lab8-"))
    root = run / "project"
    shutil.copytree(ROOT / "project", root)
    print("RUN DIRECTORY:", run)
    return root


def project_files(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*")
        if p.is_file() and not any(part in IGNORED for part in p.relative_to(root).parts)
    )


def search_code(root: Path, query: str) -> dict:
    if not query:
        raise ValueError("Supply a non-empty literal query.")
    matches = []
    for path in project_files(root):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for number, text in enumerate(lines, 1):
            if query in text:
                matches.append({"path": path.relative_to(root).as_posix(),
                                "line": number, "text": text})
    return {"matches": matches[:20], "total_matches": len(matches),
            "truncated": len(matches) > 20}


def checked_path(root: Path, path: str) -> Path:
    target = (root / path).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError("Use a path inside the project.")
    return target


def find_files(root: Path, pattern: str) -> dict:
    paths = [p.relative_to(root).as_posix() for p in project_files(root)
             if p.relative_to(root).match(pattern)]
    return {"paths": paths[:30], "total": len(paths), "truncated": len(paths) > 30}


def read_file(root: Path, path: str, offset: int = 1, limit: int = 60) -> dict:
    if offset < 1 or not 1 <= limit <= 100:
        raise ValueError("Use offset >= 1 and 1 <= limit <= 100.")
    lines = checked_path(root, path).read_text(encoding="utf-8").splitlines()
    if offset > len(lines) and lines:
        raise ValueError(f"The file has {len(lines)} lines; choose an earlier offset.")
    end = min(offset - 1 + limit, len(lines))
    return {
        "path": path,
        "total_lines": len(lines),
        "lines": [f"{i + 1}: {lines[i]}" for i in range(offset - 1, end)],
        "next_offset": end + 1 if end < len(lines) else None,
    }


def write_file(root: Path, path: str, content: str) -> dict:
    target = checked_path(root, path)
    if target.suffix == ".py":
        ast.parse(content, filename=path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"written": path}


def bash(root: Path, command: str) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in {"DASHSCOPE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"}}
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    shell = ["powershell", "-NoProfile", "-Command"] if os.name == "nt" else ["bash", "-c"]
    process = subprocess.Popen(shell + [command], cwd=root, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", start_new_session=os.name != "nt")
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        timed_out = True
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            if process.poll() is None:
                process.kill()
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        stdout, stderr = process.communicate()
    return {"stdout": stdout[:4000], "stderr": stderr[:4000],
            "exit_code": None if timed_out else process.returncode,
            "timed_out": timed_out, "truncated": len(stdout) > 4000 or len(stderr) > 4000}


def snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in project_files(root)}


def check_behavior(root: Path, before: dict[str, bytes]) -> list[dict]:
    tasks = json.loads(before["data/tasks.json"])
    env = {k: v for k, v in os.environ.items()
           if k not in {"DASHSCOPE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"}}
    env["PYTHONIOENCODING"] = "utf-8"
    results = []
    for args in ([], ["--csv"]):
        name = "csv_round_trip" if args else "ordinary_listing"
        try:
            run = subprocess.run([sys.executable, "todo_cli.py", *args], cwd=root,
                                 env=env, capture_output=True, text=True,
                                 encoding="utf-8", timeout=10)
            if args:
                expected = [["id", "title", "status"]] + [
                    [str(task[key]) for key in ("id", "title", "status")] for task in tasks
                ]
                actual = list(csv.reader(io.StringIO(run.stdout)))
            else:
                expected = "".join(f"{t['id']}: {t['title']} [{t['status']}]\n" for t in tasks)
                actual = run.stdout
            results.append({"name": name, "passed": run.returncode == 0 and actual == expected,
                            "exit_code": run.returncode, "expected": expected,
                            "actual": actual, "stderr": run.stderr})
        except (subprocess.TimeoutExpired, csv.Error) as error:
            results.append({"name": name, "passed": False, "error": str(error)})
    return results


def save_delivery(root: Path, before: dict[str, bytes], result: dict) -> None:
    after = snapshot(root)
    diff = []
    for path in sorted(before.keys() | after.keys()):
        if before.get(path) != after.get(path):
            diff.extend(difflib.unified_diff(
                before.get(path, b"").decode("utf-8").splitlines(keepends=True),
                after.get(path, b"").decode("utf-8").splitlines(keepends=True),
                fromfile="before/" + path, tofile="after/" + path))
    (root.parent / "changes.diff").write_text("".join(diff), encoding="utf-8")
    (root.parent / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties,
                           "required": required, "additionalProperties": False}}}


def toolset() -> list[dict]:
    string = {"type": "string"}
    return [
        tool("find_files", "Find project paths matching a glob such as '*.py' or 'exporters/*.py'.",
             {"pattern": string}, ["pattern"]),
        tool("search_code", "Find a literal string in project text. Returns path, line, text and a truncation flag; refine a broad query.",
             {"query": string}, ["query"]),
        tool("read", "Read numbered UTF-8 lines. Offset is 1-based; follow next_offset for more.",
             {"path": string, "offset": {"type": "integer"}, "limit": {"type": "integer"}}, ["path"]),
        tool("edit", "Replace one exact non-empty text match. Zero or multiple matches and invalid Python leave the file unchanged. Read before editing.",
             {"path": string, "old_text": string, "new_text": string}, ["path", "old_text", "new_text"]),
        tool("write", "Create or fully replace a UTF-8 file. Send complete content. Python syntax is checked before writing.",
             {"path": string, "content": string}, ["path", "content"]),
        tool("bash", "Run a shell command in the project (PowerShell on Windows, bash elsewhere). Returns stdout, stderr, exit code, timeout and truncation flags. Ten-second limit.",
             {"command": string}, ["command"]),
    ]


def run_agent(root: Path, search, edit) -> str:
    key = os.getenv("DASHSCOPE_API_KEY")
    if not key:
        raise SystemExit("Set DASHSCOPE_API_KEY before running Exercise 2.")
    client = OpenAI(api_key=key, base_url=os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
                    timeout=60, max_retries=0)
    model = os.getenv("DASHSCOPE_MODEL", "qwen3.8-flash")
    messages = [
        {"role": "system", "content": f"You are a coding agent. Work in {root}. Python: {sys.executable}. "
         "Use the tools to inspect, edit and run this project. Command execution uses "
         + ("PowerShell." if os.name == "nt" else "bash.")},
        {"role": "user", "content": TASK},
    ]
    dispatch = {"find_files": find_files, "search_code": search, "read": read_file,
                "edit": edit, "write": write_file, "bash": bash}
    try:
        for step in range(12):
            response = client.chat.completions.create(model=model, messages=messages,
                        tools=toolset(), max_tokens=4000, extra_body={"enable_thinking": False})
            choice = response.choices[0]
            reply = choice.message.model_dump(include={"role", "content", "tool_calls"}, exclude_none=True)
            messages.append(reply)
            if choice.finish_reason not in {"stop", "tool_calls"}:
                raise RuntimeError(f"Incomplete model response: {choice.finish_reason}")
            calls = reply.get("tool_calls", [])
            if not calls:
                print("MODEL CALLS:", step + 1)
                return reply.get("content", "")
            for call in calls:
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"]["arguments"])
                    print("TOOL:", name, json.dumps(args, ensure_ascii=False))
                    result = dispatch[name](root, **args)
                except (ValueError, OSError, TypeError, KeyError, SyntaxError) as error:
                    result = {"error": str(error)}
                print("RESULT:", json.dumps(result, ensure_ascii=False))
                messages.append({"role": "tool", "tool_call_id": call["id"],
                                 "content": json.dumps(result, ensure_ascii=False)})
        raise RuntimeError("Model-call limit reached; the task remains incomplete.")
    finally:
        (root.parent / "messages.json").write_text(json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")
