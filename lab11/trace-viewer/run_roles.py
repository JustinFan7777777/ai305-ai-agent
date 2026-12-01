"""Run the fixed-role trace-viewer build with the OpenAI Agents SDK.

Usage:
    uv run --no-sync python trace-viewer/run_roles.py

Edit roles.py; this wrapper dispatches the builder, reviewer, and repairer.
It uses the same DashScope OpenAI-compatible endpoint as the other Lab 11 code.
"""

import asyncio
import json
import os
import time
from pathlib import Path

from agents import (
    Agent,
    MaxTurnsExceeded,
    ModelSettings,
    OpenAIResponsesModel,
    Runner,
    RunHooks,
    function_tool,
    set_tracing_disabled,
)
from openai import AsyncOpenAI
from openai.types.shared import Reasoning
from roles import BUILDER_PROMPT, REPAIRER_PROMPT, REVIEWER_PROMPT

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "data"
MODEL = os.getenv("DASHSCOPE_MODEL", "qwen3.8-flash")
BASE_URL = os.getenv(
    "DASHSCOPE_BASE_URL",
    "https://dashscope.aliyuncs.com/compatible-mode/v1",
)
ROLE_NAMES = ("builder", "reviewer", "repairer")
TRACE_PATH = ROOT / "trace.jsonl"
TRACE_START = time.monotonic()


def emit(task_id: str, event: str, **fields) -> None:
    row = {
        "time_s": round(time.monotonic() - TRACE_START, 3),
        "task_id": task_id,
        "event": event,
        **fields,
    }
    with TRACE_PATH.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")


class TraceHooks(RunHooks):
    """Emit SDK lifecycle events directly instead of reconstructing them."""

    def __init__(self) -> None:
        self.call_number = 0
        self.current_call: dict[str, int] = {}
        self.ended: set[str] = set()

    async def on_agent_start(self, context, agent) -> None:
        emit(agent.name, "worker_start", parent_id="orchestrator")

    async def on_llm_start(self, context, agent, system_prompt, input_items) -> None:
        self.call_number += 1
        self.current_call[agent.name] = self.call_number
        emit(agent.name, "model_start", call_number=self.call_number)

    async def on_llm_end(self, context, agent, response) -> None:
        usage = getattr(response, "usage", None)
        emit(
            agent.name,
            "model_end",
            call_number=self.current_call.get(agent.name),
            total_tokens=getattr(usage, "total_tokens", None),
        )
        for item in getattr(response, "output", []) or []:
            if getattr(item, "type", None) == "function_call":
                emit(
                    agent.name,
                    "tool_call",
                    name=getattr(item, "name", "tool"),
                    arguments=getattr(item, "arguments", ""),
                    call_id=getattr(item, "call_id", None),
                )

    async def on_tool_end(self, context, agent, tool, result) -> None:
        emit(
            agent.name,
            "tool_result",
            name=getattr(tool, "name", "tool"),
            output=str(result)[:2000],
        )

    async def on_agent_end(self, context, agent, output) -> None:
        self.ended.add(agent.name)
        emit(agent.name, "message", role="assistant", content=str(output)[:2000])
        emit(agent.name, "worker_end", parent_id="orchestrator", status="completed")


def safe_path(relative: str) -> Path:
    path = (ROOT / relative).resolve()
    if path != ROOT and ROOT not in path.parents:
        raise ValueError("Path must stay inside trace-viewer/.")
    return path


def safe_read_path(relative: str) -> Path:
    path = (ROOT / relative).resolve()
    code_root = ROOT.parent
    if path != code_root and code_root not in path.parents:
        raise ValueError("Path must stay inside the lab code directory.")
    return path


def make_tools(writable: bool, readable: bool = True):
    @function_tool
    def read_file(path: str) -> str:
        """Read a project file, a role file, or a JSONL trace. Path is relative to trace-viewer/."""
        target = safe_read_path(path)
        if not target.is_file():
            raise ValueError(f"File not found: {path}")
        return target.read_text(encoding="utf-8")

    tools = [read_file] if readable else []
    if writable:
        @function_tool
        def write_file(path: str, content: str) -> str:
            """Write index.html or README.md. Path is relative to trace-viewer/."""
            if path not in {"index.html", "README.md"}:
                raise ValueError("You may write only index.html or README.md.")
            safe_path(path).write_text(content, encoding="utf-8")
            return f"wrote {path}"

        tools.append(write_file)

        @function_tool
        def replace_in_file(path: str, old: str, new: str) -> str:
            """Replace one unique exact snippet in index.html or README.md."""
            if path not in {"index.html", "README.md"}:
                raise ValueError("You may edit only index.html or README.md.")
            target = safe_path(path)
            text = target.read_text(encoding="utf-8")
            if text.count(old) != 1:
                raise ValueError(
                    f"Snippet must occur exactly once in {path}; found {text.count(old)}."
                )
            target.write_text(text.replace(old, new, 1), encoding="utf-8")
            return f"edited {path}"

        tools.append(replace_in_file)
    return tools


def instructions(role: str, prompt: str) -> str:
    boundary = {
        "builder": (
            "The existing index.html shell already parses traces, builds lanes, "
            "and computes the summary. The wrapper provides the current files in "
            "the input; complete the TODOs in attributionFor and "
            "renderHeatmap, and renderTrajectory. The current file is already in "
            "context, so do not read it again. Use one replace_in_file call per "
            "TODO, then reply. The heatmap must compress idle gaps over 5% and "
            "use active model intervals; the trajectory must be compact, not a "
            "duplicate event log. Do not launch a browser or run headless tests. "
            "Do not rewrite the whole page and do not add a server, framework, "
            "or CDN."
        ),
        "reviewer": (
            "Do not edit any file. The wrapper provides BRIEF.md, index.html, "
            "and README.md. Review code only: lanes, first stop, attribution, "
            "attribution, idle-compressed heatmap, and compact trajectory. Do not "
            "launch a browser, call a headless browser, or run UI tests. Return "
            "only PASS or at most three one-sentence findings "
            "with severity. Do not explain, quote code, or include JSON."
        ),
        "repairer": (
            "Read the reviewer findings and the current files. Fix only the "
            "reported gaps incrementally with read_file and replace_in_file; do "
            "not redesign. Recheck what you can, then list the files you changed "
            "and any issue still open."
        ),
    }[role]
    return f"{prompt.strip()}\n\nFixed constraints: {boundary}"


def project_context() -> str:
    paths = [ROOT / "BRIEF.md", ROOT / "index.html", ROOT / "README.md"]
    return "\n\n".join(
        f"--- {path.name} ---\n{path.read_text(encoding='utf-8')}"
        for path in paths
    )


def review_context() -> str:
    return project_context()

def build_input() -> str:
    return (
        "The current project is below. Complete the TODOs in attributionFor "
        "renderHeatmap, and renderTrajectory. attributionFor must return exactly "
        "one of execution, decomposition, or verification, with no description. "
        "The file is already in context; do "
        "not call read_file. Use one replace_in_file call per TODO, then reply. "
        "The heatmap must compress idle gaps over 5% and use active model "
        "intervals; the trajectory must be compact, not a duplicate event log. "
        "Keep the existing parser, lanes, and summary. Do not rewrite the whole "
        "page.\n\n"
        + project_context()
    )


def review_input() -> str:
    return (
        "Review the following code files against BRIEF.md. Do not use tools; "
        "the wrapper has provided the contents. Return findings and a PASS/FAIL "
        "verdict.\n\n"
        + review_context()
    )


def repair_input(findings: str) -> str:
    return (
        "The reviewer reported:\n\n"
        + findings
        + "\n\nThe current project is below. Repair only these findings in "
        "index.html or README.md using read_file and replace_in_file. Do not "
        "rewrite the whole page.\n\n"
        + project_context()
    )


async def run_agent(agent: Agent, prompt: str, max_turns: int, hooks: RunHooks):
    """Run one role and keep whatever files it already wrote on a turn limit."""
    try:
        result = await Runner.run(agent, prompt, max_turns=max_turns, hooks=hooks)
        return str(result.final_output), result
    except MaxTurnsExceeded:
        return "[turn limit reached; current files kept]", None


def write_run_log(
    roles: dict[str, str],
    builder: str,
    reviewer: str,
    repairer: str,
) -> None:
    (ROOT / "RUN.md").write_text(
        "# Run log\n\n"
        f"- Model: `{MODEL}`\n"
        "- Generated by `trace-viewer/run_roles.py` from `roles.py`.\n\n"
        "## Roles\n\n"
        + "\n\n".join(f"### {name.title()}\n\n{prompt}" for name, prompt in roles.items())
        + "\n\n## Builder output\n\n"
        + builder
        + "\n\n## Reviewer findings\n\n"
        + reviewer
        + "\n\n## Repairer output\n\n"
        + repairer
        + "\n",
        encoding="utf-8",
    )


async def main() -> None:
    TRACE_PATH.write_text("", encoding="utf-8")
    emit("orchestrator", "run_start")

    key = os.getenv("DASHSCOPE_API_KEY")
    if not key:
        raise SystemExit("Set DASHSCOPE_API_KEY. This wrapper calls the real model API.")

    roles = {
        "builder": BUILDER_PROMPT,
        "reviewer": REVIEWER_PROMPT,
        "repairer": REPAIRER_PROMPT,
    }
    unfinished = [
        name for name, prompt in roles.items() if prompt.strip().startswith("TODO")
    ]
    if unfinished:
        raise SystemExit(
            "Fill the TODO prompt(s) in trace-viewer/roles.py: "
            + ", ".join(unfinished)
        )
    set_tracing_disabled(True)

    async with AsyncOpenAI(api_key=key, base_url=BASE_URL) as client:
        model = OpenAIResponsesModel(model=MODEL, openai_client=client)
        settings = ModelSettings(
            temperature=0.2,
            max_tokens=16384,
            parallel_tool_calls=False,
        )
        hooks = TraceHooks()

        builder = Agent(
            name="builder",
            instructions=instructions("builder", roles["builder"]),
            model=model,
            model_settings=settings,
            tools=make_tools(writable=True, readable=True),
        )
        builder_prompt = build_input()
        emit("builder", "message", role="user", content=builder_prompt[:2000])
        builder_text, builder_result = await run_agent(builder, builder_prompt, max_turns=40, hooks=hooks)
        if "builder" not in hooks.ended:
            emit("builder", "worker_end", parent_id="orchestrator", status="turn_limit")
        print("BUILDER:", builder_text[:1000])

        reviewer = Agent(
            name="reviewer",
            instructions=instructions("reviewer", roles["reviewer"]),
            model=model,
            # Keep thinking on, but lower its effort so it does not consume the
            # whole output budget before producing a verdict.
            model_settings=ModelSettings(
                temperature=0.0,
                max_tokens=65536,
                reasoning=Reasoning(effort="medium"),
            ),
        )
        reviewer_prompt = review_input()
        emit("reviewer", "message", role="user", content=reviewer_prompt[:2000])
        reviewer_text, reviewer_result = await run_agent(reviewer, reviewer_prompt, max_turns=1, hooks=hooks)
        if "reviewer" not in hooks.ended:
            emit("reviewer", "worker_end", parent_id="orchestrator", status="turn_limit")
        print("REVIEWER:", reviewer_text[:1000])

        review_passed = reviewer_text.strip().upper().startswith("PASS")
        if review_passed:
            repairer_text = "Reviewer returned PASS; no repair requested."
            emit("repairer", "worker_start", parent_id="orchestrator")
            emit("repairer", "worker_end", parent_id="orchestrator", status="completed", summary=repairer_text)
        else:
            repairer_prompt = repair_input(reviewer_text)
            emit("repairer", "message", role="user", content=repairer_prompt[:2000])
            repairer = Agent(
                name="repairer",
                instructions=instructions("repairer", roles["repairer"]),
                model=model,
                model_settings=ModelSettings(
                    temperature=0.1,
                    max_tokens=16384,
                    parallel_tool_calls=False,
                ),
                tools=make_tools(writable=True, readable=True),
            )
            repairer_text, repairer_result = await run_agent(
                repairer,
                repairer_prompt,
                max_turns=40,
                hooks=hooks,
            )
            if "repairer" not in hooks.ended:
                emit("repairer", "worker_end", parent_id="orchestrator", status="turn_limit")
        print("REPAIRER:", repairer_text[:1000])

    checks = [
        {
            "name": "deliverables",
            "passed": (ROOT / "index.html").is_file()
            and (ROOT / "README.md").is_file(),
        }
    ]
    accepted = all(check["passed"] for check in checks)
    write_run_log(roles, builder_text, reviewer_text, repairer_text)
    emit("orchestrator", "decision", accepted=accepted, checks=checks)

    for required in ("index.html", "README.md", "RUN.md"):
        if not (ROOT / required).is_file():
            raise SystemExit(f"Missing deliverable: {required}")

    print("TRACE:", TRACE_PATH)
    print("WROTE:", ROOT / "RUN.md")
    print("OPEN:", ROOT / "index.html")

if __name__ == "__main__":
    asyncio.run(main())
