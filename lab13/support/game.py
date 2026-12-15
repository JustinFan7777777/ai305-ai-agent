"""Run python -m support.game and open the printed address. Stop with Ctrl+C."""

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from .maze import LIMIT, MOVES, URL, Maze


PAGE = Path(__file__).with_name("maze.html").read_bytes()
ADDRESS = urlsplit(URL)
lock = Lock()
maze = Maze()
run_id = None
last_action = "Ready"


class GameHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value, status=200):
        html = isinstance(value, bytes)
        body = value if html else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != ADDRESS.netloc:
            return self.send_error(403)
        if self.path == "/":
            return self.reply(PAGE)
        if self.path != "/state":
            return self.send_error(404)
        with lock:
            state = dict(grid=maze.grid(), pos=maze.pos, moves=maze.moves, limit=LIMIT,
                         key=maze.key, opened=maze.opened, event=maze.event, result=maze.result,
                         agent=bool(run_id), action=last_action)
        self.reply(state)

    def do_POST(self):
        if (self.headers.get("Host") != ADDRESS.netloc or self.headers.get("Origin", URL) != URL
                or self.headers.get_content_type() != "application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return self.send_error(400)
        with lock:
            value, status = handle(self.path, data)
        self.reply(value, status)


def handle(path, data):
    global maze, run_id, last_action
    if path in ("/start", "/reset"):
        maze = Maze()
        run_id = secrets.token_hex(16) if path == "/start" else None
        last_action = "Agent started" if run_id else "Ready"
        return {"run": run_id}, 200
    if path not in ("/action", "/stop"):
        return {}, 404
    if data.get("run") != run_id or (not run_id and "run" in data):
        return {"error": "Game reset or another player started."}, 409
    if path == "/stop":
        if not run_id:
            return {}, 409
        maze.result = maze.result or "Agent stopped"
        return {}, 200
    action = data.get("action")
    if action not in (*MOVES, "look", "interact"):
        return {}, 400
    if not maze.result:
        maze.act(action)
        last_action = f"move({action})" if action in MOVES else f"{action}()"
    return dict(feedback=maze.observation(action == "look"), result=maze.result, moves=maze.moves,
                action=last_action, event=maze.event, pos=maze.pos, key=maze.key, opened=maze.opened,
                nearby=maze.nearby(), grid=maze.explored_map() if action == "look" else None), 200


if __name__ == "__main__":
    try:
        server = ThreadingHTTPServer((ADDRESS.hostname, ADDRESS.port), GameHandler)
    except OSError:
        raise SystemExit(f"Cannot start {URL}. Check whether the game is already running.") from None
    with server:
        print(f"Open {URL} in a browser.")
        print("Arrow keys: move   Space: interact   Reset: play again")
        print("Leave this terminal open while playing. Press Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
