import os
from contextlib import asynccontextmanager, contextmanager

from agents import OpenAIChatCompletionsModel, RunConfig
from openai import APIError, AsyncOpenAI, OpenAI


LOCAL_RUN = RunConfig(tracing_disabled=True)


def model_config():
    key = os.getenv("DASHSCOPE_API_KEY")
    if not key:
        raise SystemExit("Set DASHSCOPE_API_KEY before running an agent.")
    base = os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    return key, base.rstrip("/"), os.getenv("DASHSCOPE_MODEL", "qwen3.8-flash")


@asynccontextmanager
async def model_for_run():
    key, base, model = model_config()
    async with AsyncOpenAI(api_key=key, base_url=base, timeout=60, max_retries=0) as client:
        yield OpenAIChatCompletionsModel(model=model, openai_client=client)


@contextmanager
def chat_model():
    key, base, model = model_config()
    try:
        with OpenAI(api_key=key, base_url=base, timeout=60, max_retries=0) as client:
            yield client, model
    except APIError as error:
        raise SystemExit(f"Model request failed: {type(error).__name__}. Check the API key, connection and quota.") from None
