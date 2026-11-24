"""Run: uv run --no-sync python lab10_swarm.py [--prompt ...]

Complete Exercise 1 first and set DASHSCOPE_API_KEY. The prompt below is the
exercise: write the question that all five readers receive.
"""

import argparse
import asyncio
import json
from pathlib import Path

from lab10_common import connect
from lab10_reader import run_loop

HERE = Path(__file__).resolve().parent
ROOT = HERE if (HERE / "data").exists() else HERE.parent
NOTE_LIMIT = 180
LEAD_CONTEXT_LIMIT = 2000
DOCS = sorted((ROOT / "data" / "research").glob("*.md"))
READ_DOC = {
    "type": "function",
    "function": {
        "name": "read_document",
        "description": "Read one assigned research document.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
}

RESEARCH_PROMPT = """
Compare AI coding assistants across task types and study settings.
Include task-level completion time and success, repository-maintenance time,
workplace output, study population, tool period, outcome metric, and uncertainty.
The final answer must give a cross-setting comparison, key similarities or
disagreements, external-validity threats, and a local pilot that reduces
selection bias, records elapsed time and completed-task output, randomizes
eligible tasks, and defines success criteria before the pilot begins.
Do not use outside knowledge.
"""


def dispatch(path):
    async def handle(call_id, name, args):
        target = ROOT / args["path"]
        if target.resolve() not in {item.resolve() for item in DOCS}:
            raise ValueError("Use one of the five supplied documents.")
        return {"path": args["path"], "text": target.read_text(encoding="utf-8")}
    return handle


def compact(text, limit):
    text = visible_text(text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "..."


def visible_text(reply):
    try:
        value = json.loads(reply)
    except (TypeError, json.JSONDecodeError):
        return reply
    if isinstance(value, dict):
        return value.get("summary") or value.get("content") or reply
    return reply


async def run_reader(session, index, prompt, path):
    agent_id = f"reader-{index}"
    messages = [
        {"role": "system", "content": "Read the assigned document and return a short note with the key fact, its setting, and one caveat. Do not use outside knowledge."},
        {"role": "user", "content": f"Research prompt: {prompt}\nDocument: {path}"},
    ]
    summary = compact(await run_loop(session, agent_id, messages, [READ_DOC], dispatch(path), max_turns=3), NOTE_LIMIT)
    session.event(agent_id, "completed", path=path)
    return {"agent_id": agent_id, "path": path, "summary": summary}


async def run_swarm(session, prompt):
    if len(DOCS) != 5:
        raise ValueError("Exercise 3 expects exactly five documents.")
    tasks = [asyncio.create_task(run_reader(session, i, prompt, path.relative_to(ROOT).as_posix()))
             for i, path in enumerate(DOCS, start=1)]
    notes = await asyncio.gather(*tasks)
    joined = "\n\n".join(f"[{note['path']}]\n{note['summary']}" for note in notes)
    user_content = f"Research prompt: {prompt}\n\nNotes:\n{joined}"
    if len(user_content) > LEAD_CONTEXT_LIMIT:
        raise ValueError(f"Lead context too long: {len(user_content)} > {LEAD_CONTEXT_LIMIT} characters.")
    messages = [
        {"role": "system", "content": "Synthesize the five notes. Cite file names. State uncertainty and propose a local pilot."},
        {"role": "user", "content": user_content},
    ]
    reply = await session.reply("synthesizer", messages, [])
    return notes, visible_text(reply.get("content", "")), len(user_content)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", help="Override RESEARCH_PROMPT for a comparison run.")
    args = parser.parse_args()
    prompt = args.prompt or RESEARCH_PROMPT
    if "TODO" in prompt:
        raise SystemExit("Write RESEARCH_PROMPT before running.")
    async with connect() as session:
        notes, synthesis, context_size = await run_swarm(session, prompt)
        details = {"prompt": prompt, "lead_context_chars": context_size, "readers": notes, "synthesis": synthesis}
        json_path = session.run_dir / "swarm.json"
        json_path.write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
        report = [f"PROMPT:\n{prompt}", "", f"LEAD CONTEXT: {context_size} / {LEAD_CONTEXT_LIMIT} characters", ""]
        for note in notes:
            report.extend([f"{note['agent_id']} | {note['path']}", note["summary"], ""])
        report.extend(["SYNTHESIS:", synthesis])
        report_path = session.run_dir / "swarm.md"
        report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
        print("RUN DIRECTORY:", session.run_dir)
        print("REPORT:", report_path)
        print("DETAILS:", json_path)
        print(f"LEAD CONTEXT: {context_size} / {LEAD_CONTEXT_LIMIT} characters")
        print("READERS:", ", ".join(f"{note['agent_id']}={note['path']}" for note in notes))



if __name__ == "__main__":
    asyncio.run(main())
