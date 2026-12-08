"""Exercise unknown schemas and optional capabilities without a server or model account."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import patch

from pilab_support.messages import ToolCall

from pilab.app import AppConfig, create_agent


class Block:
    def __init__(self, value):
        self.value = value

    def model_dump(self, **_):
        return self.value

    def model_dump_json(self, **_):
        return json.dumps(self.value)


class Advertised(Block):
    name, description = "read", "A novel remote lookup"


class Service:
    schema: ClassVar[dict] = {
        "type": "object",
        "properties": {"n": {"type": "integer", "minimum": 3}},
        "required": ["n"],
        "additionalProperties": False,
    }
    server_capabilities = SimpleNamespace(prompts=True, resources=True)

    def __init__(self, *_args, **_kwargs):
        self.calls = []
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        self.closed = True

    async def list_tools(self):
        return [Advertised({"inputSchema": self.schema})]

    async def list_resources(self):
        return [SimpleNamespace(uri="sample://abc")]

    async def list_prompts(self):
        arg = SimpleNamespace(name="topic", required=True, description="Subject")
        return [SimpleNamespace(name="explain", arguments=[arg])]

    async def call_tool(self, name, args, *, raise_on_error):
        assert not raise_on_error
        self.calls.append((name, args))
        return SimpleNamespace(content=[], structured_content={}, is_error=False)

    async def get_prompt(self, name, args):
        return Block({"messages": [{"role": "user", "content": {"type": "text", "text": args["topic"]}}]})


class McpContracts(unittest.TestCase):
    def test_novel_tool_collision_empty_result_prompt_and_permission(self):
        with tempfile.TemporaryDirectory() as temp, patch("pilab.tools.mcp.Client", Service):
            agent = create_agent(AppConfig(Path(temp), "offline", mcp_url="http://localhost/course/api"))
            self.addCleanup(agent.close)
            remote = agent.tools["mcp_read"]
            self.assertEqual(remote.definition()["function"]["parameters"], Service.schema)
            self.assertIn("mcp_read", [x["function"]["name"] for x in agent._definitions()])
            bad = agent.execute_tool(ToolCall(id="bad", name="mcp_read", arguments={"n": 2}))
            self.assertTrue(bad.is_error)
            self.assertEqual(agent.bridge.client.calls, [])
            good = agent.execute_tool(ToolCall(id="empty", name="mcp_read", arguments={"n": 3}))
            self.assertEqual(good.tool_call_id, "empty")
            self.assertFalse(good.is_error)
            self.assertEqual(json.loads(good.content), {"content": [], "data": {}, "is_error": False})
            self.assertEqual(agent.bridge.client.calls, [("read", {"n": 3})])
            prompt = agent.tools["get_prompt"]
            self.assertTrue(prompt.invoke({"name": "explain"}).is_error)
            self.assertIn(
                "volcano", prompt.invoke({"name": "explain", "arguments": {"topic": "volcano"}}).content
            )
            remote.read_only = False
            self.assertNotIn("mcp_read", agent.reader_tools())
            self.assertTrue(
                agent.execute_tool(ToolCall(id="deny", name="mcp_read", arguments={"n": 9})).is_error
            )
            agent.close()
            self.assertTrue(agent.bridge.client.closed)

    def test_invalid_endpoint_falls_back_to_working_local_tool(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "facts.txt").write_text("local evidence")
            agent = create_agent(AppConfig(root, "offline", mcp_url="http://127.0.0.1:1/missing"))
            self.addCleanup(agent.close)
            self.assertIn("service unavailable", agent.system_prompt)
            self.assertIsNone(agent.bridge)
            result = agent.execute_tool(ToolCall(id="local", name="read", arguments={"path": "facts.txt"}))
            self.assertIn("local evidence", result.content)
            self.assertFalse(result.is_error)


if __name__ == "__main__":
    unittest.main(verbosity=2)
