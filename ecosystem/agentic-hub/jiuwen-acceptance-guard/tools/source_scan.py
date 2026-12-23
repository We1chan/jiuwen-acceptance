"""Static scan of Python and JavaScript test files. The files are parsed, never imported or run."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from typing import Any

from .plan_review import counterexample

UI_ACTIONS = {
    "click",
    "dblclick",
    "tap",
    "fill",
    "type",
    "press",
    "check",
    "uncheck",
    "set_checked",
    "select_option",
    "send_keys",
    "submit",
    "reload",
    "refresh",
}
CHECK_NAME = re.compile(
    r"assert|expect|verify|should|ensure|validate|raises|wait_for|(^|_)check_",
    re.IGNORECASE,
)
TEXT_NAME = re.compile(
    r"text|body|html|content|output|stdout|message|msg|title|source|label|summary|status",
    re.IGNORECASE,
)
# numpy, pandas and others also have fill() and check(), so an action counts only in a browser test.
BROWSER_LIBRARY = re.compile(r"\b(?:playwright|selenium|appium|pyppeteer|splinter)\b")
PAGE_NAME = re.compile(r"page|driver|browser|locator", re.IGNORECASE)
STRING = r"""(?P<quote>['"`])(?P<value>(?:\\.|(?!(?P=quote))[^\\\n])*)(?P=quote)"""
SCRIPT_CHECKS = (
    re.compile(r"\.toContainText\(\s*" + STRING),
    re.compile(
        r"\.should\(\s*['\"](?:contain|contain\.text|include\.text)['\"]\s*,\s*"
        + STRING
    ),
    re.compile(r"expect\((?P<subject>[^;\n]*)\)\s*\.toContain\(\s*" + STRING),
)
SCRIPT_TEST = re.compile(
    r"""\b(?:test|it)(?:\.\w+)?\(\s*(['"`])(?P<name>(?:\\.|(?!\1).)*)\1"""
)
SCRIPT_COMMENT = re.compile(r"\s*(?://|/?\*)")


def _loose(line: int, test: str, check: str, value: str) -> dict[str, Any] | None:
    """Describe a contains check that a different value would also satisfy."""
    other = counterexample(value.strip()) if value.strip() else None
    if other is None:
        return None
    return {
        "line": line,
        "test": test,
        "code": "substring",
        "check": check,
        "expected": value,
        "counterexample": other,
        "advice": "字段只显示这一个值时改为完整匹配。长文案里找关键词属于合理用法，可以保留。",
    }


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        return _name(node.func)
    if isinstance(node, ast.Subscript):
        inner = node.slice
        return (
            inner.value
            if isinstance(inner, ast.Constant) and isinstance(inner.value, str)
            else _name(node.value)
        )
    if isinstance(node, ast.Await):
        return _name(node.value)
    return node.id if isinstance(node, ast.Name) else getattr(node, "attr", "")


def _root(node: ast.AST) -> str:
    """Return the first name of a chain such as page.locator(...).click."""
    while not isinstance(node, ast.Name):
        inner = getattr(node, "func", None) or getattr(node, "value", None)
        if not isinstance(inner, ast.AST):
            return ""
        node = inner
    return node.id


def _texts(node: ast.AST) -> Iterator[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, (ast.List, ast.Tuple)):
        for item in node.elts:
            yield from _texts(item)


def _contains_checks(function: ast.AST) -> Iterator[tuple[int, str, str]]:
    """Yield (line, form, literal) for each check that only looks for a piece of text."""
    for node in ast.walk(function):
        if isinstance(node, ast.Assert):
            for part in ast.walk(node.test):
                if (
                    not isinstance(part, ast.Compare)
                    or len(part.ops) != 1
                    or not isinstance(part.ops[0], ast.In)
                ):
                    continue
                # Membership in a list is an exact match, so only text-like names count.
                if TEXT_NAME.search(_name(part.comparators[0])):
                    for value in _texts(part.left):
                        yield part.lineno, "assert ... in ...", value
        elif isinstance(node, ast.Call) and node.args:
            called = _name(node)
            subject = _name(node.args[1]) if len(node.args) > 1 else ""
            if called == "to_contain_text" or (
                called == "assertIn" and TEXT_NAME.search(subject)
            ):
                for value in _texts(node.args[0]):
                    yield node.lineno, called, value


def _unchecked_action(function: ast.AST, browser: bool) -> tuple[int, str] | None:
    """Return the last page action if nothing is checked after it."""
    last: tuple[tuple[int, int], str] | None = None
    checked = (0, 0)
    for node in ast.walk(function):
        if isinstance(node, ast.Assert):
            checked = max(checked, (node.end_lineno or 0, node.end_col_offset or 0))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            if any(CHECK_NAME.search(_name(item.context_expr)) for item in node.items):
                checked = max(checked, (node.end_lineno or 0, node.end_col_offset or 0))
        elif isinstance(node, ast.Call):
            called, end = _name(node), (node.end_lineno or 0, node.end_col_offset or 0)
            if (
                isinstance(node.func, ast.Attribute)
                and called in UI_ACTIONS
                and (browser or PAGE_NAME.search(_root(node.func)))
            ):
                last = max(last or ((0, 0), ""), (end, called))
            elif CHECK_NAME.search(called):
                checked = max(checked, end)
    return (last[0][0], last[1]) if last and last[0] > checked else None


def scan_python(source: str) -> dict[str, Any]:
    """Scan the test functions of one Python file."""
    tests = [
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test")
    ]
    browser = BROWSER_LIBRARY.search(source) is not None
    findings = []
    for test in tests:
        for line, check, value in _contains_checks(test):
            if finding := _loose(line, test.name, check, value):
                findings.append(finding)
        if action := _unchecked_action(test, browser):
            findings.append(
                {
                    "line": action[0],
                    "test": test.name,
                    "code": "tail",
                    "check": action[1],
                    "advice": "最后一次页面操作之后没有任何检查，请补查操作后的最终状态。",
                }
            )
    return {
        "tests": len(tests),
        "findings": sorted(findings, key=lambda item: item["line"]),
    }


def scan_script(source: str) -> dict[str, Any]:
    """Scan one JavaScript or TypeScript file line by line for contains checks."""
    test, tests, findings = "", 0, []
    for number, line in enumerate(source.splitlines(), 1):
        if SCRIPT_COMMENT.match(line):
            continue
        if title := SCRIPT_TEST.search(line):
            test, tests = title["name"], tests + 1
        for pattern in SCRIPT_CHECKS:
            for match in pattern.finditer(line):
                subject = match.groupdict().get("subject")
                if subject is not None and not TEXT_NAME.search(subject):
                    continue
                check = (
                    match[0].split("(")[0].lstrip(".")
                    if subject is None
                    else "toContain"
                )
                if finding := _loose(number, test, check, match["value"]):
                    findings.append(finding)
    return {"tests": tests, "findings": findings}
