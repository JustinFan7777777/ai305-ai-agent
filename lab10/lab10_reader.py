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
    
    # system message is used to instruct the model about the expected format of the note.
    system_message = {
        "role": "system",
        "content": NOTE_FORMAT,
    }

    # user message is used to provide the overall research question and the specific brief for this reader.
    user_message = {
        "role": "user",
        "content": (
            f"Overall research question:\n{question}\n\n"
            f"Reader brief:\n{brief}"
        ),
    }

    # return the system message and user message as a list to be used in the child conversation.
    return [system_message, user_message]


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
    
    for _ in range(max_turns):
        # Get the model's reply based on the current messages and allowed tools.
        reply = await session.reply(agent_id, messages, tools)

        messages.append(reply)
        # append the model's reply to the messages list

        tool_calls = reply.get("tool_calls") or []
        # Check if the model's reply contains any tool calls

        if tool_calls:
            for call in tool_calls:
                # If there are tool calls, invoke the tool and get the result
                result = await session.invoke(
                    agent_id,
                    call,
                    tools,
                    dispatch,
                )

                # Append the tool result as a role="tool" message with the matching call ID
                messages.append({
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(
                        result,
                        ensure_ascii=False,
                    ),
                })

            # continue to the next iteration to get the model's reply after tool execution
            continue

        content = reply.get("content")
        # If the model's reply does not contain any tool calls,
        # check if it has content

        if isinstance(content, str) and content.strip():
            # If the content is a non-empty string, return it as the final answer
            return content.strip()

        # if the content is empty or not a string, raise a RuntimeError
        raise RuntimeError("The reader returned an empty answer.")

    # if the loop completes without returning a final answer, raise a RuntimeError,
    # indicating that the reader reached the maximum number of turns without returning a final answer.
    raise RuntimeError(
        f"The reader reached the limit of {max_turns} model turns "
        "without returning a final answer."
    )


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
        
        dispatch = library_dispatch(opened)
        # dispatch is a function that will handle the execution of tool calls made by the model.
        # it will update the opened dictionary with the source notes that the child reads.

        try:
            # run the run_loop function with a timeout of 90 seconds.
            text = await asyncio.wait_for(
                run_loop(
                    session=session,
                    agent_id=agent_id,
                    messages=messages,
                    tools=SUBAGENT_TOOLS,
                    dispatch=dispatch,
                    max_turns=max_turns,
                ),
                timeout=90,
            )

            raw_note = parse_json_response(text)
            # validate the parsed note using checked_note, which checks for required fields and validates quotes against the opened dictionary.
            
            note = checked_note(raw_note, opened)
            # checked_note will raise a ValueError if the note is invalid, which will be caught in the outer try-except block.

            status = "completed"
            # if everything goes well, set the status to "completed"
        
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
