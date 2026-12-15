"""Set DASHSCOPE_API_KEY in terminal A. Start the game in B first.
B: python -m support.game
A: python lab13_player.py
"""

import json

from support.game_client import game_session, show_turn
from support.maze import LIMIT, MOVES, URL
from support.model import chat_model


AGENT_INSTRUCTIONS = """
You are navigating a small grid maze. Your goal is to collect the key, unlock
the door, and reach the exit E within 20 moves.

Use the feedback from every tool result to choose your next action. Call look()
at the start and again when the map or nearby tiles are unclear. Explore
known-open paths toward the key first. When standing on K, call interact() to
collect it. Once you have the key and are next to the locked door, call
interact() to open it, then move through it toward E.

Avoid known walls, locked doors, and unnecessary revisits: blocked moves still
count. look() and interact() do not consume moves; only move() does. Use one
tool call at a time, and stop once the game reports a result.
"""

# look() returns the explored map, position, nearby tiles and inventory.
# Map: @ you, # wall, + visited, . new, ? unseen, K key, D locked door, E exit.
LOOK_DESCRIPTION = (
    "Call at the start or whenever you need the explored map, current position, "
    "nearby tiles, or inventory. This does not consume a move."
)

# move(direction) tries north, east, south or west. Even blocked moves count.
# The result includes the current position and the four neighboring tiles.
MOVE_DESCRIPTION = (
    "Move one tile north, east, south, or west. Call this only for a legal, "
    "useful step; a blocked attempt still consumes one of the 20 moves."
)

# interact() picks up a key on the current tile or opens an adjacent door
# with the key. Neither look nor interact uses a move.
INTERACT_DESCRIPTION = (
    "Call while standing on K to pick up the key, or while next to the locked "
    "door after getting the key to open it. This does not consume a move."
)


MAX_CALLS = 30


def tool(name, description, **properties):
    return {"type": "function", "function": {
        "name": name,
        "description": description,
        "parameters": {"type": "object", "properties": properties,
                       "required": list(properties), "additionalProperties": False},
    }}


def play(client, model, act):
    # Trace move("north") from dispatch() to the next model request.
    # Each action returns a state. Only its feedback text goes back to the model.
    def look():
        return act("look")

    def move(direction: str):
        return act(direction)

    def interact():
        return act("interact")

    tools = [
        tool("look", LOOK_DESCRIPTION),
        tool("move", MOVE_DESCRIPTION, direction={"type": "string", "enum": list(MOVES)}),
        tool("interact", INTERACT_DESCRIPTION),
    ]

    def dispatch(call):
        name = call["name"]
        try:
            args = json.loads(call["arguments"])
        except (ValueError, TypeError):
            args = None
        if name == "look" and args == {}:
            return look()
        if name == "interact" and args == {}:
            return interact()
        if name == "move" and isinstance(args, dict) and set(args) == {"direction"}:
            if args["direction"] in tuple(MOVES):
                return move(args["direction"])
        return {"feedback": "Invalid tool call. Check the tool name and arguments.", "result": ""}

    messages = [
        {"role": "system", "content": AGENT_INSTRUCTIONS},
        {"role": "user", "content": "Play the game."},
    ]
    print(f"Exercise 3 | {model} | Watch {URL}")
    print(f"Limits: {LIMIT} moves, {MAX_CALLS} model calls. Blocked moves count.", flush=True)
    for turn in range(1, MAX_CALLS + 1):
        response = client.chat.completions.create(
            model=model, messages=messages, tools=tools, tool_choice="auto",
            parallel_tool_calls=False, max_tokens=512, temperature=0,
            extra_body={"enable_thinking": False},
        )
        message = response.choices[0].message.model_dump(
            include={"role", "content", "tool_calls"}, exclude_none=True,
        )
        if not message.get("tool_calls"):
            print("The model stopped calling tools. Check your instructions.")
            return
        messages.append(message)
        for call in message["tool_calls"]:
            state = dispatch(call["function"])
            show_turn(turn, MAX_CALLS, state)
            if state["result"]:
                print(f"\nResult: {state['result']} | {state['moves']} moves | {turn} model calls")
                return
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": state["feedback"]})
    print(f"Stopped after {MAX_CALLS} model calls.")


if __name__ == "__main__":
    prompts = (AGENT_INSTRUCTIONS, LOOK_DESCRIPTION, MOVE_DESCRIPTION, INTERACT_DESCRIPTION)
    if not all(text.strip() for text in prompts):
        raise SystemExit("Fill in the agent instructions and all three tool descriptions in lab13_player.py.")
    try:
        with chat_model() as (client, model), game_session() as act:
            play(client, model, act)
    except KeyboardInterrupt:
        print("Player stopped.")
