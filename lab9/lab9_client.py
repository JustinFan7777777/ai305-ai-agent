"""Run: uv run --no-sync python lab9_client.py [--budget 75] [--url http://127.0.0.1:8000/mcp]

Complete Exercise 1 first. No API key is needed.
"""

import argparse
import asyncio

from fastmcp import Client

from lab9_common import server_target


async def inspect_server(client: Client, budget: int = 100) -> None:
    """TODO: Call search_trains once. Read structured_content["trains"].
    Keep departures before 12:00 with second_class_price_cny <= budget.
    Sort by fare, then departure. Call ticket_status with each train_id in that order.
    Print each seat check. Collect up to three rows with second_class_remaining >= 4.
    Print the picks with ID, time, fare and seats. Report errors before using counts.
    """

    # call search_trains and get the schedule
    schedule_reply = await client.call_tool("search_trains", {})
    schedule = schedule_reply.structured_content

    if not schedule or "trains" not in schedule:
        raise RuntimeError("search_trains returned no timetable data")

    # filter and sort the trains
    # 1. departure before 12:00
    # 2. second_class_price_cny <= budget
    candidates = [
        train
        for train in schedule["trains"]
        if train["departure"] < "12:00"
        and train["second_class_price_cny"] <= budget
    ]

    # sort by fare, then departure
    candidates.sort(
        key=lambda train: (
            train["second_class_price_cny"],
            train["departure"],
        )
    )

    picks = []

    for train in candidates:
        reply = await client.call_tool(
            "ticket_status",
            {"train_id": train["train_id"]},

            # do not raise an exception on error,
            # we just want to see the error message in the reply
            raise_on_error=False,
        )

        if reply.is_error:
            error_text = " ".join(
                block.text
                for block in reply.content
                if block.type == "text"
            )
            print(f"{train['train_id']} · error: {error_text}")
            continue

        # check the seat count
        seat_data = reply.structured_content

        if not seat_data or "second_class_remaining" not in seat_data:
            raise RuntimeError(
                f"ticket_status returned no seat count "
                f"for {train['train_id']}"
            )

        seats = seat_data["second_class_remaining"]

        print(f"{train['train_id']} · {seats} seats")

        # collect up to three trains with at least 4 seats
        if seats >= 4:
            picks.append((train, seats))

            if len(picks) == 3:
                break
    if not picks:
        print("No matching train")
        return

    print("\nPICKS:")
    for train, seats in picks:
        print(
            f"{train['train_id']} · "
            f"{train['departure']} · "
            f"CNY {train['second_class_price_cny']} · "
            f"{seats} seats"
        )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget", type=int, default=100)
    parser.add_argument("--url", help="Connect to an already running HTTP server.")
    args = parser.parse_args()
    async with Client(server_target(__file__, args.url)) as client:
        print("PROTOCOL:", client.protocol_version)
        await inspect_server(client, args.budget)
        rules = await client.read_resource("rail://rules")
        print("\nRESOURCE:", rules[0].text)
        prompt = await client.get_prompt("choose_train")
        print("\nPROMPT:", prompt.messages[0].content.text)


if __name__ == "__main__":
    asyncio.run(main())
