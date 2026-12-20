"""Auditable plan review. No browser or model call, no in-place changes."""
from __future__ import annotations

import re
from pathlib import Path

from .schema import Plan, WorkbenchError

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
STATUS = re.compile(r"(?:已|未|待|可|成功|完成|通过|合格|有效|正常|paid|active|valid|complete|available)", re.I)
QUOTED = re.compile(r"""[“‘「『"']([^“”‘’「」『』"'\n]{1,160})[”’」』"']""")


def counterexample(text: str) -> str | None:
    """Construct a distinct string which necessarily passes a substring check."""
    number = NUMBER.search(text)
    if number:
        # Keep the expected string contiguous, including currency symbols.
        if number.start() == 0:
            return "1" + text
        if number.end() == len(text):
            return text + ("1" if "." in number.group() else "0")
        return "撤销 " + text
    if STATUS.search(text):
        return ("un" if text.isascii() else "并非") + text
    return None


def _checked_exactly(steps, index: int, step) -> bool:
    """True when the same field is matched in full before the next action, so no counterexample can pass."""
    for later in steps[index:]:
        if not later.is_assertion:
            return False
        if later.op == "assert_text" and later.locator == step.locator and later.value == step.value:
            return True
    return False


def inspect_plan(plan: Plan) -> dict:
    findings, rows = [], []
    for case in plan.cases:
        rid, text = case.requirement.id, case.requirement.text
        asserted = []
        literals = set(QUOTED.findall(text))
        provided = {s.value for s in case.steps if s.op == "fill"}

        def flag(code, index, reason, sample=None, replacement=None):
            findings.append(dict(key=f"{rid}.{index}.{code}", requirement=rid, step=index, code=code,
                                 reason=reason, counterexample=sample, replacement=replacement))

        for index, step in enumerate(case.steps, 1):
            if not step.is_assertion:
                continue
            asserted.append(dict(step=index, op=step.op, expected=step.value))
            if step.op != "assert_contains" or step.value in provided or _checked_exactly(case.steps, index, step):
                continue
            sample = counterexample(step.value)
            if sample:
                # Substrings in composite labels are often intentional. Only offer an
                # exact-match edit for an explicitly quoted independent field.
                explicit = step.value in literals and not re.search(r"包含|片段|部分|contains?", text, re.I)
                flag("substring", index, "子串可能误认数值或状态，请核对完整字段" if explicit else
                     "子串也会匹配反例，请核对定位范围和完整预期", sample, "assert_text" if explicit else None)
        last = max((i for i, s in enumerate(case.steps, 1) if not s.is_assertion), default=0)
        checks = case.steps[last:]
        if not checks:
            flag("tail", last, "最后一次操作之后没有检查结果")
        if re.search(r"仅显示|只显示|筛选|过滤", text) and not any(
            s.op == "assert_count" or (s.op == "assert_visible" and not s.value) for s in checks
        ):
            flag("exclusion", last, "缺少排除项或结果总数检查")
        if re.search(r"勾选状态|标记为已完成|已勾选|取消勾选", text) and not any(
            s.op in {"assert_checked", "assert_attr"} for s in checks
        ):
            flag("checked", last, "未直接验证勾选状态，请确认页面是否使用复选框")
        for value in sorted(literals):
            if value not in provided and re.search(
                r"(?:显示|等于|变为|为|提示)\s*[“‘「『\"']" + re.escape(value), text
            ) and not any(str(s.value) == value or (s.locator and s.locator.selector.by == "text"
                          and s.locator.selector.value == value) for s in checks):
                flag("missing", last, f"请确认结果是否覆盖「{value}」")
        rows.append(dict(id=rid, text=text, assertions=asserted,
                         risks=sum(f["requirement"] == rid for f in findings)))
    return dict(version=1, matrix=rows, findings=findings,
                suggested=[f["key"] for f in findings if f["replacement"]])


def strengthen(plan: Plan, selected: list[str]) -> Plan:
    review = inspect_plan(plan)
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= set(review["suggested"]):
        raise WorkbenchError("请选择本计划中可采纳的建议，每项只选一次")
    draft = plan.model_dump()
    for finding in review["findings"]:
        if finding["key"] in selected:
            case = draft["cases"][int(finding["requirement"][1:]) - 1]
            case["steps"][finding["step"] - 1]["op"] = finding["replacement"]
    return Plan.model_validate(draft)


def propose(runs: Path, run_id: str, expected: str, selected: list[str]):
    from .runner import load_archived_plan
    from .evidence import Run
    from .schema import Target

    source, plan = load_archived_plan(runs, run_id)
    if source["plan_sha256"] != expected:
        raise WorkbenchError("原始摘要不匹配，请重新审查")
    new = strengthen(plan, selected)
    run = Run(runs, Target.model_validate(source["target"]), [c.requirement for c in new.cases],
              "plan", source_id=run_id, variant=source.get("variant"))
    run.data["revision"] = {"from_sha256": expected, "accepted": selected}
    run.save_plan(new)
    run.finish("planned", "已保存为新计划，确认步骤后再执行。原计划保留。")
    return run


def issue_markdown(data: dict) -> str:
    import html

    def md(value):
        return re.sub(r"([\\\x60*_\[\]()#!|])", r"\\\1", html.escape(" ".join(str(value).split())))

    lines = ["# 验收差异", "", f"运行编号 {data['id']}", "", f"计划 SHA-256 {data['plan_sha256']}", ""]
    for case in data["cases"]:
        if case["status"] not in {"failed", "error"}:
            continue
        kind = "断言不符" if case["status"] == "failed" else "执行异常，需排查环境或用例"
        lines.extend([f"## {case['id']} · {kind}", "", md(case["text"]), "", md(case["message"]), ""])
        for i, step in enumerate(case["steps"], 1):
            if step["status"] == "not_run":
                break
            locator = (step["locator"] or {}).get("selector", {})
            lines.append(f"{i}. {step['label']} {md(locator.get('name') or locator.get('value', ''))} "
                         + (md(step["expected"]) if step["expected"] is not None else ""))
            if step["status"] in {"failed", "error"}:
                lines.extend(["", "实测 " + md(step["actual"]), ""])
                if step["screenshot"]:
                    lines.extend([f"![第 {i} 步]({step['screenshot']})", ""])
    return "\n".join(lines) + "\n"
