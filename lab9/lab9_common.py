import argparse
import json
import sys
from pathlib import Path

from fastmcp.client.transports import PythonStdioTransport
from fastmcp.exceptions import ToolError
from fastmcp.experimental.transforms.code_mode import CodeMode

DATA = json.loads(
    (Path(__file__).resolve().parent / "data" / "trains.json").read_text(encoding="utf-8")
)
RULES = (
    "All trains are fictional classroom data for the scenario's tomorrow. "
    "This server only queries trains; it cannot book or reserve seats."
)
TASK = (
    "Find up to three trains from Shenzhen North to Guangzhou South tomorrow. "
    "Leave before noon, pay at most CNY 100 each, and require at least four second-class seats. "
    "Sort by fare, then departure. Return train ID, time, fare and seats."
)
RAIL_CODE_INTERFACE = (
    "Run Python on the rail server. Use a single script to filter the timetable, "
    "check seats for eligible trains and return the matching rows.\n"
    "schedule = await call_tool('search_trains', {})\n"
    "Each row of schedule['trains'] has train_id, departure ('HH:MM'), "
    "and second_class_price_cny. For a candidate row t:\n"
    "seat = await call_tool('ticket_status', {'train_id': t['train_id']})\n"
    "seat['second_class_remaining'] is the available count. Build a list with the "
    "requested fields and end the script with return picks. print() produces no tool result."
)


def search_schedule() -> dict:
    print("RAIL timetable", file=sys.stderr)
    return {
        "origin": DATA["origin"],
        "destination": DATA["destination"],
        "day": DATA["day"],
        "trains": [
            {key: value for key, value in train.items() if key != "second_class_remaining"}
            for train in DATA["trains"]
        ],
    }


def lookup_tickets(train_id: str) -> dict:
    print("RAIL seats", train_id, file=sys.stderr)
    for train in DATA["trains"]:
        if train["train_id"] == train_id:
            return {
                "train_id": train_id,
                "day": DATA["day"],
                "second_class_remaining": train["second_class_remaining"],
            }
    raise ToolError(f"Unknown train: {train_id}. Call search_trains for valid IDs.")


def serve(mcp) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", action="store_true")
    parser.add_argument("--code-mode", action="store_true")
    args = parser.parse_args()
    if args.code_mode:
        mcp.add_transform(CodeMode(
            discovery_tools=[],
            execute_description=RAIL_CODE_INTERFACE,
        ))
    if args.http:
        mcp.run(transport="http", host="127.0.0.1", port=8000)
    else:
        mcp.run()


def server_target(script: str, url: str | None = None, *, code_mode: bool = False):
    if url:
        return url
    return PythonStdioTransport(
        Path(script).with_name("lab9_server.py"), args=["--code-mode"] if code_mode else []
    )


def result_payload(result) -> dict:
    return {
        "is_error": result.is_error,
        "data": result.structured_content,
        "text": [block.text for block in result.content if block.type == "text"],
    }
