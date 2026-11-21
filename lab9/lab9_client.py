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
    raise NotImplementedError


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
