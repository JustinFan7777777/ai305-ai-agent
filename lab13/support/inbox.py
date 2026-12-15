"""Local mail transport and terminal output for Exercises 1 and 2."""

import asyncio
from contextlib import asynccontextmanager
from textwrap import fill


ADDRESS = ("127.0.0.1", 49173)


@asynccontextmanager
async def open_inbox():
    inbox = asyncio.Queue()

    async def receive(reader, writer):
        try:
            line = await reader.readline()
            if line.strip():
                inbox.put_nowait(line.decode().strip())
                writer.write(b"+")
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async with await asyncio.start_server(receive, *ADDRESS):
        print("Exercise 2 | Inbox ready. Press Ctrl+C to stop.")
        print("Terminal B: python -m support.sender", flush=True)
        yield inbox


def show_mail(number: int, mail: str) -> None:
    if mail.count("|") < 2:
        print(f"\n[{number}] {mail}", flush=True)
        return
    clock, sender, body = (part.strip() for part in mail.split("|", 2))
    print(f"\n[{number}] {clock}  {sender}")
    print(fill(body, width=76, initial_indent="    ", subsequent_indent="    "), flush=True)


def show_result(decision, message):
    print(f"    Observer: {decision}", flush=True)
    if decision == "QUIET" and message is not None:
        print("    Unexpected reminder. Check the QUIET branch in handle_mail().", flush=True)
    elif message:
        print("    Helper:   Private IM")
        print(fill(str(message), width=76, initial_indent="      ",
                   subsequent_indent="      "), flush=True)
    elif decision == "OFFER":
        print("    Missing reminder. Check handle_mail() and remind().", flush=True)
    else:
        print("    Helper:   No private IM.", flush=True)
