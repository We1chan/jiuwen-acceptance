"""Reminds the agent to look for missed failures when a test run passes."""

from __future__ import annotations

import json
import re
from typing import Any

from openjiuwen.core.single_agent.rail.base import AgentCallbackContext
from openjiuwen.harness.rails.base import DeepAgentRail

SHELL_TOOLS = {"bash", "powershell"}
TEST_COMMAND = re.compile(
    r"\b(?:pytest|unittest|playwright\s+test|cypress\s+run|jest|vitest|mocha"
    r"|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test)\b",
    re.IGNORECASE,
)
PASSED = re.compile(
    r"\b[1-9]\d*\s+(?:tests?\s+)?(?:passed|passing)\b|^OK\b|All specs passed",
    re.IGNORECASE | re.MULTILINE,
)
FAILED = re.compile(
    r"\b[1-9]\d*\s+(?:tests?\s+)?(?:failed|failing|errors?)\b|^FAILED\b",
    re.IGNORECASE | re.MULTILINE,
)
REMINDER = {
    "cn": (
        "\n\n[验收漏检检查] 测试通过只说明现有断言成立，断言太松时，出错的页面也能通过。"
        "向用户汇报前，请用 check_test_gaps 检查这次运行的测试文件，并说明发现。已检查且未改动的不必重复。"
    ),
    "en": (
        "\n\n[Acceptance gap check] Passing only means the existing assertions hold; a loose one also passes on a "
        "broken page. Before reporting, run check_test_gaps on the test files of this run and mention what it finds. "
        "Skip files already checked and unchanged."
    ),
}


def _command(raw: Any) -> str:
    try:
        arguments = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return ""
    command = arguments.get("command") if isinstance(arguments, dict) else None
    return command if isinstance(command, str) else ""


def is_passed_run(tool_name: str, tool_args: Any, output: str) -> bool:
    """Tell whether a shell call ran tests and its output reports passes and no failures."""
    return (
        tool_name in SHELL_TOOLS
        and TEST_COMMAND.search(_command(tool_args)) is not None
        and PASSED.search(output) is not None
        and FAILED.search(output) is None
    )


class PassedTestsRail(DeepAgentRail):
    """Adds one line to the output of a passed test run, just before the model reads it."""

    def __init__(self) -> None:
        super().__init__()
        self._language = "cn"

    def init(self, agent: Any) -> None:
        """Remember the language the agent works in."""
        builder = getattr(agent, "system_prompt_builder", None)
        self._language = "en" if getattr(builder, "language", "cn") == "en" else "cn"

    async def after_tool_call(self, ctx: AgentCallbackContext) -> None:
        """Append the reminder to the tool message of a passed test run."""
        message = ctx.inputs.tool_msg
        output = getattr(message, "content", None)
        if isinstance(output, str) and is_passed_run(
            ctx.inputs.tool_name, ctx.inputs.tool_args, output
        ):
            ctx.inputs.tool_msg = message.model_copy(
                update={"content": output + REMINDER[self._language]}
            )
