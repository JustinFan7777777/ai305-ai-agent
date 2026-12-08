"""Discover model-facing capabilities on one read-only Streamable HTTP endpoint."""

import asyncio
import json
import re
import threading
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import Future, wait
from contextlib import suppress
from urllib.parse import urlsplit

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from jsonschema import validators

from pilab.tools.base import ToolOutput


class RemoteTool:
    def __init__(self, name, description, schema, handler, bridge, *, read_only=True):
        self.name, self.description, self.schema = name, description, schema
        self.handler, self.bridge, self.read_only = handler, bridge, read_only
        validator = validators.validator_for(schema)
        validator.check_schema(schema)
        self.validator = validator(schema)

    def definition(self):
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.schema},
        }

    def invoke(self, arguments, *, guard=None):
        try:
            # Do not reconstruct a Pydantic model from a subset of JSON Schema.
            # Validating the exact advertised document retains nested constraints,
            # local references, enums, alternatives and additionalProperties.
            self.validator.validate(arguments)
            return self.bridge.call(self.handler, arguments, guard=guard)
        except Exception as error:
            return ToolOutput(content=f"MCP {self.name}: {error}", is_error=True)


class McpBridge:
    def __init__(self, url: str, reserved):
        target = urlsplit(url)
        if target.scheme not in {"http", "https"} or not target.hostname:
            raise ValueError("Expected a full HTTP(S) MCP endpoint")
        self.url = url
        self.names = set(reserved)
        self.tools = []
        self.ready = Future()
        self.notices = []
        self.closing = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True, name="pilab-mcp")
        self.thread.start()
        try:
            self.ready.result(timeout=20)
        except BaseException:
            self.close()
            raise

    def _serve(self):
        try:
            asyncio.run(self._lifetime())
        except (Exception, asyncio.CancelledError) as exc:
            if not self.ready.done():
                self.ready.set_exception(exc)

    async def _catalog(self, name, list_items):
        # Tools, resources and prompts have separate MCP capabilities. A failed
        # catalog must not discard successfully discovered operations in another.
        try:
            return await list_items()
        except Exception as exc:
            self.notices.append(f"MCP {name} catalog unavailable ({type(exc).__name__}).")
            return []

    async def _lifetime(self):
        self.loop = asyncio.get_running_loop()
        self.owner = asyncio.current_task()
        self.stop = asyncio.Event()
        if self.closing.is_set():
            return
        # The task entering the SDK context owns its exit too. Individual calls
        # run on this same loop, including those issued by background readers.
        async with Client(StreamableHttpTransport(self.url), timeout=10, init_timeout=8) as client:
            self.client = client
            for item in await self._catalog("tools", client.list_tools):
                spec = item.model_dump(by_alias=True, mode="json", exclude_none=True)
                annotations = spec.get("annotations", {})
                read_only = (
                    annotations.get("readOnlyHint") is not False
                    and annotations.get("destructiveHint") is not True
                )
                self._add(
                    item.name,
                    item.description or "",
                    spec["inputSchema"],
                    self._tool_call(item.name),
                    read_only=read_only,
                )
            caps = client.server_capabilities
            if getattr(caps, "resources", None) is not None:
                resources = await self._catalog("resources", client.list_resources)
                if resources:
                    self._add(
                        "read_resource",
                        "Read one listed MCP resource by its exact URI.",
                        {
                            "type": "object",
                            "properties": {"uri": {"enum": [str(r.uri) for r in resources]}},
                            "required": ["uri"],
                            "additionalProperties": False,
                        },
                        self._resource,
                    )
            if getattr(caps, "prompts", None) is not None:
                prompts = await self._catalog("prompts", client.list_prompts)
                if prompts:
                    variants = []
                    for p in prompts:
                        args = p.arguments or []
                        arg_schema = {
                            "type": "object",
                            "properties": {
                                a.name: {"type": "string", "description": a.description or ""} for a in args
                            },
                            "required": [a.name for a in args if a.required],
                            "additionalProperties": False,
                        }
                        variants.append(
                            {
                                "properties": {"name": {"const": p.name}, "arguments": arg_schema},
                                "required": ["name", "arguments"] if arg_schema["required"] else ["name"],
                            }
                        )
                    self._add(
                        "get_prompt",
                        "Get listed MCP prompt messages by name and arguments.",
                        {
                            "type": "object",
                            "properties": {"name": {"type": "string"}, "arguments": {"type": "object"}},
                            "oneOf": variants,
                            "additionalProperties": False,
                        },
                        self._prompt,
                    )
            if not self.tools and self.notices:
                raise RuntimeError("No usable MCP capabilities after discovery")
            self.ready.set_result(None)
            await self.stop.wait()

    def _add(self, original, description, schema, handler, *, read_only=True):
        base = re.sub(r"[^A-Za-z0-9_-]", "_", original)[:64] or "remote"
        name = base
        if name in self.names:
            name = ("mcp_" + base)[:64]
        suffix = 2
        while name in self.names:
            name = f"mcp_{base[:48]}_{suffix}"
            suffix += 1
        self.names.add(name)
        self.tools.append(RemoteTool(name, description, schema, handler, self, read_only=read_only))

    def _tool_call(self, original):
        async def dispatch(args):
            result = await self.client.call_tool(original, args, raise_on_error=False)
            # Falsy data (0, {}, [], "") and successful empty content are valid.
            # Only the protocol flag determines whether this observation failed.
            content = [b.model_dump(mode="json", by_alias=True, exclude_none=True) for b in result.content]
            return ToolOutput(
                content=json.dumps(
                    {"content": content, "data": result.structured_content, "is_error": result.is_error},
                    ensure_ascii=False,
                ),
                is_error=result.is_error,
            )

        return dispatch

    async def _resource(self, args):
        blocks = await self.client.read_resource(args["uri"])
        return ToolOutput(content=json.dumps([b.model_dump(mode="json") for b in blocks]))

    async def _prompt(self, args):
        prompt = await self.client.get_prompt(args["name"], args.get("arguments", {}))
        return ToolOutput(content=prompt.model_dump_json(by_alias=True, exclude_none=True))

    def call(self, handler: Callable[..., Awaitable], args, *, guard=None):
        if not self.thread.is_alive() or self.stop.is_set():
            raise RuntimeError("service unavailable: connection closed")
        pending = asyncio.run_coroutine_threadsafe(handler(args), self.loop)
        try:
            deadline = time.monotonic() + 12
            while not pending.done():
                if guard:
                    guard()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("MCP call timed out")
                # Wake on completion; periodic checks also honor the owning reader's cancellation.
                wait([pending], timeout=min(0.05, remaining))
            return pending.result()
        finally:
            if not pending.done():
                pending.cancel()

    def close(self):
        self.closing.set()
        if self.thread.is_alive() and hasattr(self, "owner"):
            # Discovery can still be waiting on a network call when startup
            # times out. Cancel the owning task so its async context unwinds.
            callback = self.stop.set if self.ready.done() else self.owner.cancel
            # The loop may finish between the liveness check and shutdown.
            with suppress(RuntimeError):
                self.loop.call_soon_threadsafe(callback)
        self.thread.join()
