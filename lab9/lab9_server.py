"""Run: uv run --no-sync python lab9_server.py [--http]

Default: a client starts this script over stdio. No model or API key is needed.
Keep stdout for MCP messages; send any debug output to stderr.
"""

from fastmcp import FastMCP

from lab9_common import RULES, TASK, lookup_tickets, search_schedule, serve

mcp = FastMCP("Rail tools")


@mcp.tool
def search_trains() -> dict:
    """List timetable rows in trains, with train_id, departure and second_class_price_cny."""
    return search_schedule()


# TODO: Register ticket_status with @mcp.tool and return lookup_tickets(train_id).
# Before editing, run fastmcp list and note that ticket_status is missing.
# After editing, list again: find train_id in properties and required, then call G1003.
def ticket_status(train_id: str) -> dict:
    """Return tomorrow's seat count in second_class_remaining for one train ID."""
    raise NotImplementedError


@mcp.resource("rail://rules")
def travel_rules() -> str:
    """Read the scope and limits of the classroom railway service."""
    return RULES


@mcp.prompt
def choose_train() -> str:
    """Prepare a request to find a suitable morning train."""
    return TASK


if __name__ == "__main__":
    serve(mcp)
