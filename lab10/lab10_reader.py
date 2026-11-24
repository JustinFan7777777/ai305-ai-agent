"""Run: uv run --no-sync python lab10_reader.py [--turns N]

Set DASHSCOPE_API_KEY. Long outputs are written under the printed run directory.
"""

import asyncio
import json

from openai import APITimeoutError, OpenAIError

from lab10_common import (
    NOTE_FORMAT,
    QUESTION,
    SUBAGENT_TOOLS,
    TIME_BRIEF,
    checked_note,
    connect,
    library_dispatch,
    local_reader_checks,
    parse_json_response,
    reader_arguments,
)


def worker_messages(question, brief):
    """Create fresh messages for one reader.

    Args:
        question: The overall research question shared by all readers.
        brief: The narrow assignment for this reader.

    Returns:
        A system message and a user message for the child conversation.
    """
    # TODO: Build a system message and a user message from the overall question
    # and this brief. Put NOTE_FORMAT in the system message; pass
    # SUBAGENT_TOOLS to run_loop rather than putting tools in the messages.
    raise NotImplementedError


async def run_loop(session, agent_id, messages, tools, dispatch, max_turns):
    """Run model/tool turns until a final answer or the turn limit.

    Args:
        session: Host session that calls the model and writes trace events.
        agent_id: Identifier used to label this child's trace events.
        messages: The child's own conversation list.
        tools: Tool definitions this child is allowed to use.
        dispatch: Async handler that executes one selected tool call.
        max_turns: Maximum number of model requests.

    Returns:
        The final assistant text.

    Raises:
        RuntimeError: If the child returns an empty answer or reaches the limit.
    """
    # TODO: This function is async, so each model reply and each tool execution
    # must be awaited. Append every tool result as a role="tool" message with
    # the matching call ID before asking the model again. Return the final
    # text, or raise RuntimeError after max_turns.
    raise NotImplementedError


async def run_subagent(session, call_id, question, brief, *, parent_id="lead", max_turns=6):
    """Run one bounded reader and return its structured result.

    Args:
        session: Host session used by the child loop.
        call_id: Stable suffix used to form the reader's agent ID.
        question: Research question shared by all readers.
        brief: The narrow assignment for this reader.
        parent_id: Caller identifier recorded in the trace.
        max_turns: Maximum number of model requests in the child loop.

    Returns:
        A result containing agent_id, status, findings, and a gap.
    """
    agent_id = "reader-" + call_id
    opened = {}
    session.event(agent_id, "created", parent_id=parent_id, call_id=call_id, brief=brief)
    try:
        messages = worker_messages(question, brief)
        session.event(agent_id, "running")
        # TODO: Start run_loop with the allowed tools and that dispatch.
        # Use asyncio.wait_for to cap the whole loop at 90 seconds, then parse
        # and validate its final note. Keep timeout errors separate from other
        # failures. The opened dictionary records exactly which source notes
        # this child read so checked_note can validate its quotes.
        raise NotImplementedError
    except (TimeoutError, APITimeoutError) as error:
        status = "timed_out"
        note = {"findings": [], "gap": str(error) or "Reader deadline reached."}
    except asyncio.CancelledError:
        session.event(agent_id, "cancelled")
        raise
    except (RuntimeError, ValueError, OpenAIError) as error:
        status = "failed"
        note = {"findings": [], "gap": str(error)}
    result = {"agent_id": agent_id, "status": status, **note}
    session.event(agent_id, status, opened=list(opened), result=result)
    return result


async def main():
    """Run local checks, then execute one live subagent and save artifacts."""
    args = reader_arguments()
    async with connect() as session:
        messages = worker_messages(QUESTION, TIME_BRIEF)
        input_path = session.run_dir / "reader_input.json"
        input_path.write_text(json.dumps(messages, indent=2, ensure_ascii=False), encoding="utf-8")
        checks_path = session.run_dir / "reader_checks.txt"
        checks_path.write_text("\n\n".join(await local_reader_checks()) + "\n", encoding="utf-8")
        result = await run_subagent(session, "d1", QUESTION, TIME_BRIEF,
                                    parent_id="exercise", max_turns=args.turns)
        result_path = session.run_dir / "reader_result.json"
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print("RUN DIRECTORY:", session.run_dir)
        print("INPUT:", input_path)
        print("CHECKS:", checks_path)
        print("RESULT:", result_path)
        print("STATUS:", result["status"])


if __name__ == "__main__":
    asyncio.run(main())
