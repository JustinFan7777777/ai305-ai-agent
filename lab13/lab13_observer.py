"""Set DASHSCOPE_API_KEY and run python lab13_observer.py."""

import asyncio

from agents import Agent, Runner

from support.inbox import show_mail
from support.model import LOCAL_RUN, model_for_run


MAIL = (
    "13:05 | Mei | The review slides are online. No reply needed.",
    "13:10 | Mei | Reply by 14:00 today. Pick 15:00 or 16:00 for today's project review.",
    "13:15 | Robotics Club | Robotics talk on Friday at 16:00 in Room 203. No reply needed.",
)


OBSERVER = """
You receive one email in the format: current time | sender | body.
Return exactly one label: OFFER or QUIET.

Return OFFER only when the email clearly requires a reply and its reply deadline
is from 0 through 60 minutes after the current time, inclusive. Use the current
time in the header and the actual reply deadline in the body. Do not mistake a
meeting, appointment, or event time for a reply deadline.

Return QUIET if no reply is needed, no reply deadline is stated, or the deadline
has passed or is more than 60 minutes away. Respect any date stated in the email;
if the deadline date is omitted, treat it as today.

Output only the label, with no punctuation or explanation.
"""


def make_observer(model) -> Agent:
    return Agent(name="Observer", model=model, instructions=OBSERVER)


def parse_decision(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("Observer output must be a string label.")

    # Normalize case and whitespace without accepting extra words.
    decision = text.strip().upper()

    if decision not in ("OFFER", "QUIET"):
        raise ValueError(f"Expected OFFER or QUIET, got {text!r}")

    return decision


async def observe(observer: Agent, mail: str) -> str:
    result = await Runner.run(
        observer,
        mail,
        max_turns=1,
        run_config=LOCAL_RUN,
    )

    return parse_decision(result.final_output)


async def main():
    async with model_for_run() as model:
        observer = make_observer(model)
        print(f"Exercise 1 | Observer | {len(MAIL)} emails")
        for number, mail in enumerate(MAIL, 1):
            show_mail(number, mail)
            decision = await observe(observer, mail)
            print(f"    Observer: {decision}", flush=True)


if __name__ == "__main__":
    if not OBSERVER.strip():
        raise SystemExit("Write OBSERVER in lab13_observer.py first.")
    asyncio.run(main())
