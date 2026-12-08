"""Set DASHSCOPE_API_KEY. Run: python lab12_scan.py."""

import asyncio
from pathlib import Path

from agents import Agent, RunConfig, Runner, ToolCallOutputItem, function_tool

from lab12_model import model_for_run


REVIEW_PROMPT = """Before answering, call read_file with "buggy_goto_fail.c" and inspect
the numbered source it returns. Base every claim only on that source; some declarations
are omitted, so do not infer their contents.

Report:
- The file and exact line of the unconditional jump.
- How execution reaches that jump after the hash-update calls.
- Which hash-finalization and signature-verification steps it skips.
- The value returned through `err` when both shown hash-update calls succeed,
  and why that does not establish that the signature was verified.
- A minimal source-level correction and which steps would then execute.

Cite the relevant line numbers from the returned source. Do not claim behavior
that cannot be supported by the excerpt."""

SOURCE = Path(__file__).resolve().parent / "data" / "buggy_goto_fail.c"


@function_tool
def read_file(file: str) -> str:
    """Read buggy_goto_fail.c with line numbers."""
    if file != SOURCE.name:
        raise ValueError(f"Choose {SOURCE.name}.")
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    return "\n".join(f"{number}: {line}" for number, line in enumerate(lines, start=1))


async def scan() -> None:
    if not REVIEW_PROMPT.strip():
        raise SystemExit("Fill in REVIEW_PROMPT for Exercise 3.")

    async with model_for_run() as model:
        agent = Agent(name="code reviewer", model=model, tools=[read_file])
        result = await Runner.run(
            agent,
            REVIEW_PROMPT,
            max_turns=4,
            run_config=RunConfig(tracing_disabled=True),
        )

    read_source = any(
        isinstance(item, ToolCallOutputItem)
        and isinstance(item.output, str)
        and item.output.startswith("1: ")
        for item in result.new_items
    )
    if not read_source:
        raise SystemExit(f"Ask the agent to use read_file on {SOURCE.name} before answering.")
    print(f"read_file returned numbered source from {SOURCE.name}.\n")
    print(result.final_output)


if __name__ == "__main__":
    asyncio.run(scan())
