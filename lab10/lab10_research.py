"""Run: uv run --no-sync python lab10_research.py [--question ...]

Run the research process with the specified question.
Complete Exercise 1 first. Set DASHSCOPE_API_KEY. Long outputs go to the run directory.
"""

import asyncio
import json

from openai import OpenAIError

from lab10_common import (
    READER_BRIEFS,
    connect,
    format_report,
    normalize_report,
    parse_json_response,
    research_arguments,
)
from lab10_reader import run_subagent


async def spawn_subagent(session, tasks, call_id, question, brief):
    """Start one background reader without waiting for it.

    Args:
        session: Host session used by the child.
        tasks: Mapping from agent_id to an asyncio.Task.
        call_id: Stable suffix used to form the reader's agent ID.
        question: Research question shared by all readers.
        brief: The narrow assignment for this reader.

    Returns:
        The new agent ID, which is also the key in tasks.
    """
    # TODO: Use asyncio.create_task to start the child now. Store that Task
    # under its agent ID and return the ID without waiting for the child.
    
    agent_id = "reader-" + call_id

    # Create a new asyncio task to run the subagent with the provided parameters.
    # The task is stored in the tasks dictionary using the agent_id as the key.
    task = asyncio.create_task(
        run_subagent(
            session=session,
            call_id=call_id,
            question=question,
            brief=brief,
            parent_id="lead",
        )
    )

    # store the created task in the tasks dictionary with the agent_id as the key.
    tasks[agent_id] = task

    # return the agent_id to indicate that the subagent has been spawned successfully.
    return agent_id


async def get_subagent_result(tasks, agent_id, wait=True):
    """Inspect or wait for one background reader.

    Args:
        tasks: The same agent_id-to-Task mapping filled by spawn_subagent.
        agent_id: The child to inspect.
        wait: Whether to await the child instead of returning its current status.

    Returns:
        The final child result, or a running status when wait is false.
    """
    # TODO: Reject an unknown ID. With wait=False, check whether the stored
    # Task is done and otherwise report running. With wait=True, await the Task
    # and return its result; awaiting a finished Task also works.
    
    # Check if the provided agent_id exists in the tasks dictionary.
    # If it does not exist, raise a KeyError to indicate that the agent ID is unknown.
    if agent_id not in tasks:
        raise KeyError(f"Unknown agent ID: {agent_id}")

    task = tasks[agent_id]

    # if wait is False, check if the task is done.
    # If it is not done, return a status indicating that the subagent is still running.
    if wait:
        return await task

    # if wait is False, check if the task is done.
    if task.done():
        return task.result()

    # If the task is not done and wait is False,
    # return a status indicating that the subagent is still running.
    return {
        "agent_id": agent_id,
        "status": "running",
    }


async def run_research(session, question):
    """Start the three fixed subagents and synthesize one report."""
    tasks = {}
    agent_ids = []
    for index, brief in enumerate(READER_BRIEFS, start=1):
        agent_ids.append(await spawn_subagent(session, tasks, f"d{index}", question, brief))
    children = [await get_subagent_result(tasks, agent_id, wait=True) for agent_id in agent_ids]
    notes = [{key: child.get(key) for key in ("agent_id", "status", "findings", "gap")}
             for child in children]
    messages = [
        {"role": "system", "content": "Synthesize the three subagent notes. Return exactly one JSON object with claims, uncertainty and pilot. Each claim is {\"text\": \"...\", \"sources\": [\"source ID\"]}. uncertainty and pilot are plain strings. At most three claims, two sentences per field. No markdown and no extra fields."},
        {"role": "user", "content": f"Question: {question}\nSubagent notes: {json.dumps(notes, ensure_ascii=False)}"},
    ]
    reply = await session.reply("synthesizer", messages, [])
    report = normalize_report(parse_json_response(reply.get("content", "")))
    return report, children


async def main():
    """Run the three subagents and save structured and Markdown reports."""
    args = research_arguments()
    async with connect() as session:
        try:
            report, children = await run_research(session, args.question)
            details = {"report": report, "children": children}
            json_path = session.run_dir / "research_report.json"
            json_path.write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
            report_path = session.run_dir / "research_report.md"
            report_path.write_text(format_report(report, children), encoding="utf-8")
            print("RUN DIRECTORY:", session.run_dir)
            print("REPORT:", report_path)
            print("DETAILS:", json_path)
            print("WORKERS:", ", ".join(f"{child['agent_id']}={child['status']}" for child in children))
        except (OpenAIError, RuntimeError, ValueError) as error:
            session.event("lead", "stopped", reason=str(error))
            raise SystemExit(f"Research stopped: {error}") from None


if __name__ == "__main__":
    asyncio.run(main())
