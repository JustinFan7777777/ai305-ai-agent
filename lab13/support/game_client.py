"""Connect to the local game and display each turn in terminal A."""

import json
from contextlib import contextmanager
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from .maze import LIMIT, URL


LOCAL = build_opener(ProxyHandler({}))


def _post(path, **data):
    request = Request(URL + path, data=json.dumps(data).encode(), headers={"Content-Type": "application/json"})
    try:
        with LOCAL.open(request, timeout=4) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 409:
            raise SystemExit("This run was reset. Start the player again to play a new game.") from None
        raise SystemExit(f"Game request failed (HTTP {error.code}).") from None
    except (URLError, TimeoutError):
        raise SystemExit("Run python -m support.game in terminal B first. Leave it running.") from None


@contextmanager
def game_session():
    run = _post("/start")["run"]

    def act(action):
        return _post("/action", run=run, action=action)

    try:
        yield act
    finally:
        _post("/stop", run=run)


def show_turn(turn, max_calls, state):
    label = f"[Call {turn:02}/{max_calls}]"
    if "action" not in state:
        print(f"\n{label} {state['feedback']}", flush=True)
        return
    row, column = state["pos"]
    key = "held" if state["key"] else "not held"
    door = "open" if state["opened"] else "locked"
    print(f"\n{label} {state['action']:<14} {state['event']}")
    print(f"    Moves {state['moves']:2}/{LIMIT}  |  Row {row}, col {column}  |  Key: {key}  |  Door: {door}")
    nearby = "  ".join(f"{d.title()}: {tile}" for d, tile in state["nearby"].items())
    print(f"    {nearby}", flush=True)
    if state["grid"]:
        legend = ("@ you       # wall", "+ visited   . new", "? unseen    K key", "D door      E exit")
        for i, line in enumerate(state["grid"]):
            note = "     " + legend[i] if i < len(legend) else ""
            print("    " + " ".join(line) + note, flush=True)
