"""Finish Exercise 1 first. Keep DASHSCOPE_API_KEY set in terminal A.
A: python lab13_mail.py
B: python -m support.sender
"""

import asyncio

from agents import Agent, Runner

from lab13_observer import make_observer, observe
from support.inbox import open_inbox, show_mail, show_result
from support.model import LOCAL_RUN, model_for_run


HELPER = """
Create one concise, one-line private reminder for the recipient based only on
the original email. Preserve the sender's name, the reply deadline (including
any stated date), and every available choice. Do not choose an option for the
recipient, invent details, write or send a reply to the sender, or add an
explanation or label. Output only the reminder on one line.
"""


def make_helper(model) -> Agent:
    return Agent(name="Helper", model=model, instructions=HELPER)


async def remind(helper: Agent, mail: str) -> str:
    result = await Runner.run(
        helper,
        mail,
        max_turns=1,
        run_config=LOCAL_RUN,
    )

    return result.final_output


async def handle_mail(
    observer: Agent,
    helper: Agent,
    mail: str,
) -> tuple[str, str | None]:
    decision = await observe(observer, mail)

    if decision == "OFFER":
        # Only OFFER warrants the additional Helper model call.
        return decision, await remind(helper, mail)

    return decision, None


async def main():
    async with model_for_run() as model, open_inbox() as inbox:
        observer = make_observer(model)
        helper = make_helper(model)
        number = 0
        while True:
            mail = await inbox.get()
            number += 1
            show_mail(number, mail)
            try:
                decision, message = await handle_mail(observer, helper, mail)
            except ValueError as error:
                print(f"Skipped this email: {error}", flush=True)
                continue
            show_result(decision, message)


if __name__ == "__main__":
    if not HELPER.strip():
        raise SystemExit("Write HELPER in lab13_mail.py first.")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
