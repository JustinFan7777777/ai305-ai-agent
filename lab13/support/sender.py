"""Run python -m support.sender for manual delivery or add --every 4 for a timed batch."""

import argparse
import socket
import time

from lab13_observer import MAIL
from .inbox import ADDRESS, show_mail


def deliver(mail: str) -> None:
    try:
        with socket.create_connection(ADDRESS, timeout=3) as client:
            client.sendall((mail + "\n").encode())
            if client.recv(1) != b"+":
                raise SystemExit("The inbox did not confirm delivery.")
    except ConnectionRefusedError:
        raise SystemExit("Start the inbox in terminal A first.") from None
    clock, sender, _ = mail.split("|", 2)
    print(f"Queued: {clock.strip()}  {sender.strip()}  |  See terminal A for the result.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Send fictional mail to the local Lab 13 inbox.")
    parser.add_argument("--every", type=int, metavar="SECONDS", help="send the three examples in order")
    args = parser.parse_args()
    if args.every is not None:
        if args.every < 1:
            parser.error("Choose at least one second between messages.")
        print(f"Sending {len(MAIL)} emails, {args.every} seconds apart.")
        for index, mail in enumerate(MAIL):
            if index:
                time.sleep(args.every)
            show_mail(index + 1, mail)
            deliver(mail)
        return

    print("Exercise 2 | Send mail")
    for number, mail in enumerate(MAIL, 1):
        show_mail(number, mail)
    print("\nChoose 1, 2 or 3, or enter a fictional email. The model sees its text.")
    print("Format    HH:MM | From | Body")
    print("Example   13:00 | Mei | Please reply by 14:00 today.")
    print("Try again with 12:59 to compare the decisions.")
    while True:
        try:
            entry = input("Send (Enter to quit)> ").strip()
        except EOFError:
            return
        if not entry:
            return
        if entry in {"1", "2", "3"}:
            deliver(MAIL[int(entry) - 1])
        elif entry.count("|") >= 2:
            deliver(entry)
        else:
            print("Choose a number or include the time, sender and body.")


if __name__ == "__main__":
    main()
