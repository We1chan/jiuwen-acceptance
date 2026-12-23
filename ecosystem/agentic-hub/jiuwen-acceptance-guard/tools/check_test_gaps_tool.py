"""The check_test_gaps tool: which checks would still pass if the page were wrong."""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from openjiuwen.core.foundation.tool import Tool, ToolCard
from openjiuwen.core.sys_operation.cwd import get_cwd

from .plan_review import OPERATIONS, InputError, review_plan
from .source_scan import scan_python, scan_script

MAX_BYTES = 2 * 1024 * 1024
MAX_FILES = 300
MAX_FINDINGS = 60
SCRIPT_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
TEST_FILE = re.compile(
    r"(?:test_.*|.*_test)\.py|.*\.(?:spec|test|cy)\.[cm]?[jt]sx?", re.IGNORECASE
)
SKIPPED_FOLDERS = {
    "node_modules",
    "site-packages",
    "__pycache__",
    "venv",
    "dist",
    "build",
}
NOTE = (
    "静态检查，没有运行测试，也没有打开页面。发现只表示这条检查可能漏掉错误，不表示产品有缺陷。"
    "没有发现也不等于没有漏检。JavaScript 和 TypeScript 文件只查文本包含类检查。"
)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise InputError("JSON 对象含重复字段")
    return value


def _read(path: Path) -> str:
    with path.open("rb") as source:
        raw = source.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InputError("文件超过 2 MiB")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError("文件不是 UTF-8 编码") from exc


def _scan(path: Path) -> dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        try:
            report = review_plan(json.loads(_read(path), object_pairs_hook=_unique))
        except json.JSONDecodeError as exc:
            raise InputError(f"JSON 格式有误（第 {exc.lineno} 行）") from exc
        return {"tests": report["cases"], "findings": report["findings"]}
    if suffix == ".py":
        try:
            return scan_python(_read(path))
        except SyntaxError as exc:
            raise InputError(f"Python 语法有误（第 {exc.lineno} 行）") from exc
    if suffix in SCRIPT_SUFFIXES:
        return scan_script(_read(path))
    raise InputError("只支持 .py、.js、.ts 等测试文件和验收计划 .json")


def _test_files(folder: Path) -> tuple[list[Path], bool]:
    """List the test files under a folder, and whether the list was cut short."""
    found: list[Path] = []
    for parent, folders, names in os.walk(folder):
        folders[:] = sorted(
            name
            for name in folders
            if name not in SKIPPED_FOLDERS and not name.startswith(".")
        )
        for name in sorted(names):
            if TEST_FILE.fullmatch(name):
                if len(found) == MAX_FILES:
                    return found, True
                found.append(Path(parent, name))
    return found, False


def _check_path(raw: str) -> dict[str, Any]:
    # A relative path belongs to the conversation's project, not to the server process.
    path = Path(get_cwd(), Path(raw).expanduser()).resolve()
    if path.is_dir():
        files, truncated = _test_files(path)
        if not files:
            raise InputError(
                "目录里没有找到测试文件（test_*.py、*_test.py、*.spec.*、*.test.*、*.cy.*）"
            )
    elif path.is_file():
        files, truncated = [path], False
    else:
        raise InputError(f"路径不存在：{raw}")
    tests, findings, skipped = 0, [], []
    for file in files:
        name = file.relative_to(path).as_posix() if path.is_dir() else file.name
        try:
            report = _scan(file)
        except (OSError, InputError, RecursionError) as exc:
            if not path.is_dir():
                raise
            reason = str(exc) if isinstance(exc, InputError) else type(exc).__name__
            skipped.append({"file": name, "reason": reason})
            continue
        tests += report["tests"]
        findings += [{"file": name, **finding} for finding in report["findings"]]
    result: dict[str, Any] = {
        "files": len(files) - len(skipped),
        "tests": tests,
        "findings": findings,
    }
    if skipped:
        result["skipped"] = skipped
    if truncated:
        result["truncated"] = (
            f"测试文件超过 {MAX_FILES} 个，只检查了前 {MAX_FILES} 个，请按子目录分批检查。"
        )
    return result


def _check_cases(cases: Any) -> dict[str, Any]:
    if not isinstance(cases, list):
        raise InputError("cases 应为数组")
    plan = [
        {
            "requirement": {"id": case.get("id"), "text": case.get("requirement")},
            "steps": case.get("steps"),
        }
        if isinstance(case, dict)
        else case
        for case in cases
    ]
    report = review_plan({"cases": plan})
    return {"tests": report["cases"], "findings": report["findings"]}


def check(inputs: dict[str, Any]) -> dict[str, Any]:
    """Check one path or a list of cases and return the findings."""
    path, cases = inputs.get("path"), inputs.get("cases")
    if bool(path) == bool(cases):
        raise InputError("请在 path 和 cases 中填写一项")
    if path and not isinstance(path, str):
        raise InputError("path 应为字符串")
    result = _check_path(path) if path else _check_cases(cases)
    total = len(result["findings"])
    result["findings"] = result["findings"][:MAX_FINDINGS]
    return {"success": True, "total_findings": total, **result, "note": NOTE}


class CheckTestGapsTool(Tool):
    """Find checks that a wrong page would still satisfy."""

    def __init__(self) -> None:
        super().__init__(
            ToolCard(
                id="check_test_gaps",
                name="check_test_gaps",
                description=(
                    "检查测试用例的断言是否太松，找出页面出错时仍会通过的检查，并给出反例。"
                    "在用户要求审查测试或验收用例、询问测试是否可靠，或测试刚刚通过、准备汇报结果时使用。"
                    "只读取文件，不运行测试。配合 acceptance-gap-review 技能解释结果。"
                    "path 和 cases 二选一。"
                ),
                input_params={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": (
                                "测试文件或目录，相对路径以当前项目为准。支持 Python（pytest、unittest、"
                                "Playwright、Selenium）、JavaScript/TypeScript（Playwright、Cypress、Jest）"
                                "和 Jiuwen Acceptance 的 plan.json。目录会递归查找测试文件。"
                            ),
                        },
                        "cases": {
                            "type": "array",
                            "description": "用户用文字描述的用例，逐条整理后传入。",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {
                                        "type": "string",
                                        "description": "用例编号，如 R1",
                                    },
                                    "requirement": {
                                        "type": "string",
                                        "description": "需求原文，保留引号",
                                    },
                                    "steps": {
                                        "type": "array",
                                        "description": "按顺序的操作和检查",
                                        "items": {
                                            "type": "object",
                                            "properties": {
                                                "op": {
                                                    "type": "string",
                                                    "enum": sorted(OPERATIONS),
                                                    "description": (
                                                        "assert_contains 表示包含某段文字，assert_text 表示完全相同"
                                                    ),
                                                },
                                                "value": {
                                                    "type": [
                                                        "string",
                                                        "boolean",
                                                        "integer",
                                                    ],
                                                    "description": (
                                                        "输入或期望值。visible、checked、enabled 用布尔值，"
                                                        "count 用整数，click、check、reload 不填"
                                                    ),
                                                },
                                            },
                                            "required": ["op"],
                                        },
                                    },
                                },
                                "required": ["id", "requirement", "steps"],
                            },
                        },
                    },
                },
            )
        )

    async def invoke(self, inputs: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        """Run the check, reporting any problem with the input as a failed result."""
        try:
            return await asyncio.to_thread(check, inputs or {})
        except InputError as exc:
            return {"success": False, "error": str(exc)}
        except (OSError, RecursionError) as exc:
            return {"success": False, "error": f"无法读取：{type(exc).__name__}"}

    async def stream(
        self, inputs: dict[str, Any], **kwargs: Any
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield the single result of invoke."""
        yield await self.invoke(inputs, **kwargs)

    def render_for_llm(self, output: Any) -> str:
        """Give the model plain JSON instead of a Python dict."""
        return json.dumps(output, ensure_ascii=False)
