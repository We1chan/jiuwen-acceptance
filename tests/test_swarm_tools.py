from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class SwarmToolsTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_tool_returns_structured_result_and_replays_the_same_plan(self):
        with tempfile.TemporaryDirectory() as root:
            process = StdioServerParameters(
                command=sys.executable, args=["-m", "acceptance_agent.swarm", "--project-root", root],
            )
            async with stdio_client(process) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                self.assertEqual({tool.name for tool in tools}, {
                    "acceptance_demo", "acceptance_preview", "acceptance_replay", "acceptance_review", "acceptance_revise", "acceptance_remember", "acceptance_supplement",
                })
                first = await session.call_tool("acceptance_demo", {"variant": "broken"})
                self.assertFalse(first.isError, first)
                self.assertIsNotNone(first.structuredContent)
                base = first.structuredContent
                self.assertEqual(base["summary"]["failed"], 1)
                self.assertTrue(Path(base["report"]).is_file())
                second = await session.call_tool("acceptance_replay", {"run_id": base["id"], "variant": "fixed"})
                self.assertFalse(second.isError, second)
                self.assertIsNotNone(second.structuredContent)
                fixed = second.structuredContent
                self.assertEqual(fixed["summary"]["passed"], 5)
                self.assertEqual(fixed["plan_sha256"], base["plan_sha256"])

                review = await session.call_tool("acceptance_review", {"run_id": base["id"]})
                self.assertEqual(review.structuredContent["sha256"], base["plan_sha256"])
                self.assertEqual(len(review.structuredContent["matrix"]), 5)
                plan = Path(fixed["result"]).with_name("plan.json")
                plan.write_text(plan.read_text(encoding="utf-8") + "\n", encoding="utf-8")
                changed = await session.call_tool("acceptance_replay", {"run_id": fixed["id"]})
                self.assertTrue(changed.isError)

                remote = await session.call_tool("acceptance_preview", {
                    "base_url": "http://example.com", "requirements": ["添加任务"],
                })
                self.assertTrue(remote.isError)
                message = remote.content[0].text
                self.assertIn("项目地址必须使用本机 HTTP", message)
                self.assertNotIn("validation error", message)


if __name__ == "__main__":
    unittest.main()
