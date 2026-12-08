import os
from contextlib import asynccontextmanager

from agents import Agent, OpenAIChatCompletionsModel, RunConfig, Runner
from openai import AsyncOpenAI


@asynccontextmanager
async def model_for_run():
    key = os.getenv("DASHSCOPE_API_KEY")
    if not key:
        raise SystemExit("Set DASHSCOPE_API_KEY. All three exercises call the DashScope model API.")
    base = os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    async with AsyncOpenAI(api_key=key, base_url=base, timeout=60, max_retries=0) as client:
        yield OpenAIChatCompletionsModel(
            model=os.getenv("DASHSCOPE_MODEL", "qwen3.8-flash"), openai_client=client,
        )


async def generate_python(task: str) -> str:
    async with model_for_run() as model:
        agent = Agent(
            name="Monty Python writer",
            instructions=(
                "Write a short Python snippet for the Monty sandbox. Return only source code. "
                "For file access in Monty, import Path from pathlib and use relative paths. "
                "Use path.read_text() with no arguments and path.write_text(text) with one "
                "positional string. These methods do not accept encoding or other keywords. "
                "The final line must be an expression whose value is the result. Do not print it."
            ),
            model=model,
        )
        result = await Runner.run(
            agent, task, max_turns=1, run_config=RunConfig(tracing_disabled=True),
        )
    if not isinstance(result.final_output, str):
        raise ValueError("The model returned no Python code.")
    code = result.final_output.strip()
    lines = code.splitlines()
    if lines and lines[0].lower() in {"```", "```py", "```python"} and lines[-1] == "```":
        code = "\n".join(lines[1:-1]).strip()
    if not code:
        raise ValueError("The model returned no Python code.")
    return code
