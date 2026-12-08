"""Exercise real Lab 9 HTTP endpoints; start the course servers and export DIRECT_URL and CODE_URL."""

import json
import os
import unittest

from pilab.tools.mcp import McpBridge


class RailwayTests(unittest.TestCase):
    def check_service(self, url, code_mode):
        # Reserving ticket_status emulates a future local tool with the same name.
        # The on-wire name still has to be the railway server's original name.
        bridge = McpBridge(url, {"ticket_status"})
        self.addCleanup(bridge.close)
        tools = {t.name: t for t in bridge.tools}
        if code_mode:
            target = tools["execute"]
            self.assertNotIn("mcp_ticket_status", tools)
        else:
            target = tools["mcp_ticket_status"]
        for train, seats in [("G1003", 12), ("G1001", 0), ("G9999", None)]:
            args = {"train_id": train}
            if code_mode:
                args = {"code": f"return await call_tool('ticket_status', {args!r})"}
            reply = target.invoke(args)
            body = json.loads(reply.content)
            self.assertEqual(reply.is_error, seats is None)
            self.assertEqual(body["is_error"], reply.is_error)
            if seats is None:
                self.assertIn("Unknown train", str(body["content"]))
            else:
                self.assertEqual(body["data"]["second_class_remaining"], seats)
        resource = tools["read_resource"]
        self.assertIn("cannot book", resource.invoke({"uri": "rail://rules"}).content)
        self.assertTrue(resource.invoke({"uri": "rail://unknown"}).is_error)
        prompt = tools["get_prompt"]
        self.assertIn("messages", json.loads(prompt.invoke({"name": "choose_train"}).content))
        self.assertTrue(prompt.invoke({"name": "unknown"}).is_error)
        self.assertTrue(target.invoke({}).is_error)
        bridge.close()
        self.assertFalse(bridge.thread.is_alive())

    def test_direct(self):
        self.check_service(os.environ["DIRECT_URL"], False)

    def test_code_mode(self):
        self.check_service(os.environ["CODE_URL"], True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

