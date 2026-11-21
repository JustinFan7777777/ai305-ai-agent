import json
from pathlib import Path


def load_tasks():
    path = Path(__file__).resolve().parent / "data" / "tasks.json"
    return json.loads(path.read_text(encoding="utf-8"))
