"""Review of structured acceptance cases. Nothing in the input is executed."""

from __future__ import annotations

import re
from typing import Any

ACTIONS = {"click", "check", "uncheck", "fill", "press", "select", "reload"}
FLAGS = {"assert_checked", "assert_enabled", "assert_visible"}
TEXTS = {"assert_contains", "assert_text", "assert_attr", "assert_value"}
OPERATIONS = ACTIONS | FLAGS | TEXTS | {"assert_count"}
MAX_TEXT = 4096


class InputError(ValueError):
    """The input cannot be reviewed. The message is shown to the user."""


def counterexample(value: str) -> str | None:
    """Return a different value that still contains the text, or None if none is evident."""
    if re.match(r"\d", value):
        return "1" + value
    if re.search(r"\d$", value):
        return value + ("1" if "." in value else "0")
    if re.search(r"已|未|待|成功|完成|通过|有效|合格|正常|可用", value):
        return "并非" + value
    if re.fullmatch(
        r"paid|available|active|valid|complete|approved|locked", value, re.IGNORECASE
    ):
        return (
            "in" if value.lower() in {"active", "valid", "complete"} else "un"
        ) + value
    return None


def _check_step(step: Any, where: str) -> None:
    if not isinstance(step, dict) or not isinstance(step.get("op"), str):
        raise InputError(f"{where} 的 op 必须为字符串")
    op, value = step["op"], step.get("value")
    if op not in OPERATIONS:
        raise InputError(
            f"{where} 的操作类型不受支持，可用：{'、'.join(sorted(OPERATIONS))}"
        )
    if op in FLAGS and not isinstance(value, bool):
        raise InputError(f"{where} 需要布尔值")
    if op == "assert_count" and (type(value) is not int or value < 0):
        raise InputError(f"{where} 需要非负整数")
    if op in TEXTS | {"fill", "select", "press"} and not isinstance(value, str):
        raise InputError(f"{where} 需要文本值")
    if op == "assert_contains" and not value.strip():
        raise InputError(f"{where} 不应使用空子串")
    if isinstance(value, str) and len(value) > MAX_TEXT:
        raise InputError(f"{where} 文本超过 {MAX_TEXT} 字符")


def _requirement(case: Any, number: int) -> tuple[str, str]:
    requirement = case.get("requirement") if isinstance(case, dict) else None
    if not isinstance(requirement, dict):
        raise InputError(f"第 {number} 条缺少 requirement 对象")
    name, text = requirement.get("id"), requirement.get("text")
    if not isinstance(name, str) or not re.fullmatch(r"[\w.-]{1,64}", name):
        raise InputError(f"第 {number} 条编号不合法")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        raise InputError(f"{name} 缺少需求文本或文本过长")
    return name, text


def _review_case(
    name: str, text: str, steps: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    last = max(
        (i for i, step in enumerate(steps, 1) if step["op"] in ACTIONS), default=0
    )
    checks = steps[last:]
    findings: list[dict[str, Any]] = []

    def flag(step: int, code: str, advice: str, **details: Any) -> None:
        findings.append(
            {"id": name, "step": step, "code": code, "advice": advice, **details}
        )

    if not checks:
        flag(last, "tail", "在最后一次操作后补查最终业务状态。")
    filtered = re.search(
        r"仅显示|只显示|筛选|过滤|filter|only show", text, re.IGNORECASE
    )
    if filtered and not any(
        step["op"] == "assert_count"
        or (step["op"] == "assert_visible" and step["value"] is False)
        for step in checks
    ):
        flag(
            last or 1,
            "exclusion",
            "加一条不符合条件的数据，检查其不可见或核对结果总数。",
        )
    ticked = re.search(
        r"勾选状态|标记为已完成|已勾选|取消勾选|checkbox", text, re.IGNORECASE
    )
    if ticked and not any(
        step["op"] in {"assert_checked", "assert_attr"} for step in checks
    ):
        flag(last or 1, "checked", "检查控件的实际勾选状态，避免只看标签。")
    provided = [step["value"] for step in steps if step["op"] == "fill"]
    for number, step in enumerate(steps, 1):
        if step["op"] != "assert_contains" or step["value"] in provided:
            continue
        value = step["value"]
        other = counterexample(value)
        if other is None:
            continue
        quotes = ("“”", "‘’", "「」", "『』", '""', "''")
        exact = any(left + value + right in text for left, right in quotes)
        exact = exact and not re.search(
            r"包含|片段|部分|contains?", text, re.IGNORECASE
        )
        advice = (
            "核实为独立字段后可改用 assert_text。"
            if exact
            else "核对定位范围及预期是否完整。允许子串时保留原检查。"
        )
        candidate = "assert_text" if exact else None
        flag(
            number,
            "substring",
            advice,
            expected=value,
            counterexample=other,
            candidate=candidate,
        )
    return findings


def review_plan(plan: Any) -> dict[str, Any]:
    """Review a version 1 plan and list the checks that a wrong result could satisfy."""
    version = plan.get("schema_version", 1) if isinstance(plan, dict) else None
    if type(version) is not int or version != 1:
        raise InputError("需要版本 1 的 JSON 对象")
    cases = plan.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 200:
        raise InputError("cases 应含 1 至 200 条用例")
    seen: set[str] = set()
    findings: list[dict[str, Any]] = []
    for number, case in enumerate(cases, 1):
        name, text = _requirement(case, number)
        if name in seen:
            raise InputError(f"第 {number} 条编号重复")
        seen.add(name)
        steps = case.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
            raise InputError(f"{name} 应含 1 至 100 步")
        for position, step in enumerate(steps, 1):
            _check_step(step, f"{name} 第 {position} 步")
        findings += _review_case(name, text, steps)
    return {"cases": len(cases), "findings": findings}
