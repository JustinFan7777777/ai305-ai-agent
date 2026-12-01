import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

from openai import AsyncOpenAI

ROOT = Path(__file__).resolve().parent
FILES = ("stats.py", "mean_cli.py")
MAX_RUN_CALLS = 12
MAX_WORKER_ROUNDS = 6
MAX_OUTPUT_TOKENS = 2000
WORKER_TIMEOUT_S = 90
TASK = (
    "Fix the average calculator. mean([]) must raise ValueError with the message "
    "'values must not be empty'. The CLI must catch ValueError, print its message "
    "to stderr, and exit 1 without a traceback. Valid numeric input must keep its "
    "behavior: '2 4' prints 'Mean: 3.0' and exits 0. Use only the standard library."
)
JOBS = {
    "function": {
        "task_id": "function",
        "owned_file": "stats.py",
        "goal": "Implement the mean function's empty-input behavior.",
    },
    "cli": {
        "task_id": "cli",
        "owned_file": "mean_cli.py",
        "goal": "Implement CLI error handling while preserving valid output.",
    },
}


def new_run() -> Path:
    """Create an isolated run directory with one untouched starting project."""
    root = Path(tempfile.mkdtemp(prefix=ROOT.name + "-"))
    shutil.copytree(ROOT / "project", root / "project")
    print("RUN DIRECTORY:", root)
    return root


def snapshot(project: Path) -> dict[str, str]:
    """Read the two files whose content defines the project baseline."""
    return {
        name: (project / name).read_text(encoding="utf-8")
        for name in FILES
    }


def revision(project: Path) -> str:
    """Return a short Host-computed identifier for the starting project."""
    data = json.dumps(snapshot(project), sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()[:12]


def tool(name: str, description: str, properties: dict) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            },
        },
    }


READ = tool(
    "read_file",
    "Read one of the two project files.",
    {"path": {"type": "string", "enum": list(FILES)}},
)
WRITE = tool(
    "write_file",
    "Replace your assigned file with complete Python source.",
    {
        "path": {"type": "string", "enum": list(FILES)},
        "content": {"type": "string"},
    },
)


class Session:
    """Shared Host state for model calls, budgets, and JSONL trace events."""

    def __init__(
        self,
        client: AsyncOpenAI,
        root: Path,
        max_calls: int = MAX_RUN_CALLS,
    ):
        self.client = client
        self.root = root
        self.model = os.getenv("DASHSCOPE_MODEL", "qwen3.8-flash")
        self.max_calls = max_calls
        self.calls = 0
        self.started = time.monotonic()

    def event(self, task_id: str, event: str, **fields) -> None:
        row = {
            "time_s": round(time.monotonic() - self.started, 3),
            "task_id": task_id,
            "event": event,
            **fields,
        }
        with (self.root / "trace.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    async def model_request(
        self,
        task_id: str,
        messages: list[dict],
        tools: list[dict],
    ):
        """Make one budgeted model request and record start, end, and usage."""
        if self.calls >= self.max_calls:
            raise RuntimeError("The whole run exhausted its model-call budget.")
        self.calls += 1
        call_number = self.calls
        self.event(task_id, "model_start", call_number=call_number)
        try:
            reply = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools,
                max_tokens=MAX_OUTPUT_TOKENS,
                extra_body={"enable_thinking": False},
            )
        except Exception as error:
            self.event(
                task_id,
                "model_error",
                call_number=call_number,
                error_type=type(error).__name__,
                error=str(error),
            )
            raise
        choice = reply.choices[0]
        self.event(
            task_id,
            "model_end",
            call_number=call_number,
            total_tokens=reply.usage.total_tokens if reply.usage else None,
            finish_reason=choice.finish_reason,
        )
        return choice


@asynccontextmanager
async def connect(root: Path):
    key = os.getenv("DASHSCOPE_API_KEY")
    if not key:
        raise SystemExit("Set DASHSCOPE_API_KEY. These exercises call the real model API.")
    async with AsyncOpenAI(
        api_key=key,
        base_url=os.getenv(
            "DASHSCOPE_BASE_URL",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
        ),
        timeout=60.0,
        max_retries=0,
    ) as client:
        session = Session(client, root)
        session.event("orchestrator", "run_start")
        yield session


def file_dispatch(project: Path, owned_file: str | None):
    """Return a tool handler that enforces one writable file per worker."""
    async def dispatch(name: str, args: dict):
        path = args["path"]
        if path not in FILES:
            raise ValueError("Use a supplied project file.")
        if name == "read_file":
            return {
                "path": path,
                "content": (project / path).read_text(encoding="utf-8"),
            }
        if name != "write_file" or path != owned_file:
            raise ValueError("This worker may only write its assigned file.")
        (project / path).write_text(args["content"], encoding="utf-8")
        return {"written": path}

    return dispatch


async def run_loop(
    session: Session,
    task_id: str,
    messages: list[dict],
    tools: list[dict],
    dispatch,
    max_rounds: int = MAX_WORKER_ROUNDS,
) -> str:
    """Run one worker loop until it returns a report or exhausts its rounds."""
    offered = {item["function"]["name"] for item in tools}
    session.event(task_id, "context", messages=messages, tools=sorted(offered))
    for _ in range(max_rounds):
        choice = await session.model_request(task_id, messages, tools)
        if choice.finish_reason not in {"stop", "tool_calls"}:
            raise RuntimeError(f"Incomplete model response: {choice.finish_reason}")
        message = choice.message.model_dump(
            include={"role", "content", "tool_calls"},
            exclude_none=True,
        )
        messages.append(message)
        calls = message.get("tool_calls") or []
        if not calls:
            if not message.get("content", "").strip():
                raise RuntimeError("The worker returned no report.")
            return message["content"]
        for call in calls:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"]["arguments"])
                if not isinstance(args, dict):
                    raise ValueError("Tool arguments must be an object.")
                if name not in offered:
                    raise ValueError("The tool is not available to this agent.")
                session.event(
                    task_id,
                    "tool_call",
                    name=name,
                    arguments=args,
                    call_id=call["id"],
                )
                print(task_id, "->", name, args.get("path", ""))
                result = await dispatch(name, args)
            except (ValueError, KeyError, TypeError, OSError) as error:
                result = {"error": str(error)}
            session.event(
                task_id,
                "tool_result",
                name=name,
                result=result,
                call_id=call["id"],
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )
    raise RuntimeError("This agent reached its model-call limit without a final report.")


async def run_worker(
    session: Session,
    job: dict,
    project: Path,
    messages: list[dict],
    parent_id: str = "orchestrator",
    timeout_s: float = WORKER_TIMEOUT_S,
) -> dict:
    """Run one bounded worker and return an artifact the merge gate can inspect."""
    before = snapshot(project)
    base_id = revision(project)
    task_id = job["task_id"]
    session.event(
        task_id,
        "worker_start",
        parent_id=parent_id,
        base_id=base_id,
        owned_file=job["owned_file"],
    )
    try:
        summary = await asyncio.wait_for(
            run_loop(
                session,
                task_id,
                messages,
                [READ, WRITE],
                file_dispatch(project, job["owned_file"]),
            ),
            timeout=timeout_s,
        )
        status, error = "completed", None
    except TimeoutError as exc:
        status, summary, error = "timed_out", None, str(exc) or "Worker deadline reached."
    except Exception as exc:
        status, summary, error = "failed", None, str(exc)
    changed = [
        name
        for name, value in snapshot(project).items()
        if value != before[name]
    ]
    result = {
        "task_id": task_id,
        "status": status,
        "summary": summary,
        "owned_file": job["owned_file"],
        "changed_files": changed,
        "workspace": str(project),
        "base_id": base_id,
        "error": error,
    }
    session.event(
        task_id,
        "worker_end",
        parent_id=parent_id,
        **{key: value for key, value in result.items() if key != "task_id"},
    )
    return result


def verify_project(project: Path) -> list[dict]:
    """Run the supplied behavior checks against one integrated project."""
    cases = [
        ("valid CLI", ["mean_cli.py", "2", "4"], 0, "Mean: 3.0\n", ""),
        (
            "empty CLI",
            ["mean_cli.py"],
            1,
            "",
            "values must not be empty\n",
        ),
        ("negative values", ["mean_cli.py", "-2", "2"], 0, "Mean: 0.0\n", ""),
        (
            "function contract",
            [
                "-c",
                "from stats import mean\n"
                "try:\n"
                "    mean([])\n"
                "except ValueError as e:\n"
                "    print(str(e))\n"
                "else:\n"
                "    raise SystemExit(2)\n"
                "print(mean([2, 4]))",
            ],
            0,
            "values must not be empty\n3.0\n",
            "",
        ),
    ]
    results = []
    for name, args, exit_code, stdout, stderr in cases:
        try:
            completed = subprocess.run(
                [sys.executable, *args],
                cwd=project,
                capture_output=True,
                text=True,
                timeout=5,
                env={
                    **{
                        key: os.environ[key]
                        for key in ("PATH", "SYSTEMROOT")
                        if key in os.environ
                    },
                    "PYTHONDONTWRITEBYTECODE": "1",
                },
            )
            actual = {
                "exit_code": completed.returncode,
                "stdout": completed.stdout,
                "stderr": completed.stderr,
            }
            passed = actual == {
                "exit_code": exit_code,
                "stdout": stdout,
                "stderr": stderr,
            }
        except subprocess.TimeoutExpired:
            actual = {"error": "Check timed out after 5 seconds."}
            passed = False
        results.append({"name": name, "passed": passed, "actual": actual})
        print("PASS:" if passed else "FAIL:", name)
        if not passed:
            print(json.dumps(actual, ensure_ascii=False))
    return results


def worker_messages(job: dict) -> list[dict]:
    """Create a fresh conversation for one worker and its owned file."""
    return [
        {
            "role": "system",
            "content": (
                TASK
                + " Read the current files before editing. "
                + f"You may write only {job['owned_file']}. "
                + "Finish with changed files, the reason for the change, and "
                + "behavior still unchecked. Do not claim that checks ran."
            ),
        },
        {"role": "user", "content": job["goal"]},
    ]
