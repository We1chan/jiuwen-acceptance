"""Evidence-based triage and optional probes. Uses no model and never opens a browser."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .review import QUOTED, inspect_plan
from .schema import MAX_STEPS_PER_CASE, Case, Plan, Requirement, Step, Target, WorkbenchError

TITLES = {
    "locator": "定位异常", "contract": "用例预期冲突", "difference": "产品行为待核实",
    "environment": "执行环境异常", "weak": "通过但疑似漏检", "unresolved": "证据不足",
}


def diagnose(data: dict) -> list[dict]:
    rows = []
    for case in data["cases"]:
        def add(code, step, why, next_step):
            rows.append(dict(requirement=case["id"], step=step, code=code, title=TITLES[code],
                             evidence=why, advice=next_step))

        if case["status"] not in ("passed", "failed", "error"):
            continue
        literals = QUOTED.findall(case["text"])
        for i, s in enumerate(case["steps"], 1):
            if s["status"] == "not_run":
                break
            expected, actual = s["expected"], s["actual"]
            if s["status"] == "error":
                msg = s["message"]
                if "定位器" in msg:
                    add("locator", i, msg, "检查截图中的目标是否存在，核对同名元素及作用域。暂不判产品失败。")
                elif any(word in msg for word in ("截图", "轨迹", "请求失败", "响应超时", "同源")):
                    add("environment", i, msg, "核对服务、浏览器和证据目录，恢复后原样复验。")
                else:
                    add("unresolved", i, msg, "核对边界限制和执行轨迹，不自动重试该操作。")
                break
            if s["status"] == "failed":
                if s["op"] in ("assert_text", "assert_value") and actual in literals and expected not in literals:
                    add("contract", i, "实测值与需求中的引文一致，但用例期望不同。",
                        "区分输入和结果，先核实需求，再修改预期。不要按实测值自动放宽检查。")
                elif actual == "控件不存在" or (s["op"] == "assert_visible" and actual is False):
                    add("unresolved", i, "未观察到期望元素，可能是选择器变化或页面确实缺少内容。",
                        "与正常版对照同一步截图和选择器。")
                else:
                    add("difference", i, "浏览器完成操作，实际结果与断言不符。",
                        "核实业务预期，在正常版复用同一摘要。单次差异不能直接确定根因。")
                break
            if (s["op"] == "assert_contains" and expected in literals and isinstance(actual, str)
                    and expected in actual and actual.strip() != expected.strip()
                    and any(f["step"] == i and f["requirement"] == case["id"] and f["replacement"]
                            for f in data["review"]["findings"])):
                add("weak", i, "实测文本包含期望片段，但完整值不同。请查看该步截图。",
                    "确认定位到独立字段后，补测完整匹配，并在正常版复验。")
        if case["status"] == "error" and not any(r["requirement"] == case["id"] for r in rows):
            add("environment", None, case["message"], "检查初始页面、浏览器和证据文件。")
    return rows


def probes(plan: Plan):
    """Each draft inherits the exact original interaction sequence and adds no action."""
    candidates = {}
    findings = inspect_plan(plan)["findings"]
    for c in plan.cases:
        rid = c.requirement.id
        for i, act in enumerate(c.steps, 1):
            if act.op in ("check", "uncheck"):
                check = Step(op="assert_checked", locator=act.locator, value=act.op == "check")
                name = "核实勾选状态" if check.value else "核实取消勾选"
            elif (act.op == "press" and act.value == "Enter" and i >= 2 and c.steps[i-2].op == "fill"
                  and c.steps[i-2].locator == act.locator and c.steps[i-2].value.strip()):
                check = Step(op="assert_value", locator=act.locator, value="")
                name = "提交后输入框应清空（须确认业务要求）"
            elif act.op == "assert_contains" and any(
                    f["requirement"] == rid and f["step"] == i and f["replacement"]
                    for f in findings):
                check = Step(op="assert_text", locator=act.locator, value=act.value)
                name = "独立结果字段完整匹配「" + act.value[:70] + "」"
            else:
                continue
            tail = c.steps[i:]
            checks = []
            for step in tail:
                if not step.is_assertion:
                    break
                checks.append(step)
            if any(s.locator == check.locator and s.op == check.op for s in checks):
                continue
            text = f"补测 {rid} 第 {i} 步 · {name}"
            if " 补测 R" in c.requirement.text or len(c.steps) >= MAX_STEPS_PER_CASE or len(c.requirement.text + text) > 599:
                continue
            # New standalone case includes the original checks. Never drop a later assertion.
            case = Case(requirement=Requirement(id="R1", text=c.requirement.text+" "+text),
                        steps=c.steps[:i]+[check]+tail)
            candidates[f"{rid}.{i}.{check.op}"] = (text, case)
    return candidates


def draft(runs: Path, run_id: str, sha256: str, key: str):
    from .runner import load_archived_plan
    from .evidence import Run
    data, plan = load_archived_plan(runs, run_id)
    if sha256 != data["plan_sha256"]:
        raise WorkbenchError("摘要已变化，请重新审阅")
    pair = probes(plan).get(key)
    if not pair:
        raise WorkbenchError("该补测项不属于原计划")
    title, case = pair
    child = Run(runs, Target.model_validate(data["target"]), [case.requirement], "plan",
                source_id=run_id, variant=data.get("variant"))
    child.data["supplement"] = {"title": title, "key": key, "from_sha256": sha256}
    child.save_plan(Plan(cases=[case]))
    child.finish("planned", "仅生成一条独立补测用例。请核对全部操作和新增断言，确认后执行。")
    return child


def signature(data, step):
    scope = data["target"]
    if data.get("variant") in ("normal", "counter"):
        scope = "builtin-todo"
    elif data.get("variant") in ("broken", "fixed"):
        scope = "builtin-board"
    payload = [scope, step.locator.model_dump(), step.value]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def recall(root, data, plan):
    # No page text, credentials or arbitrary instructions in the local index.
    folder = root / ".review-history"
    matches = []
    for f in data["review"]["findings"]:
        if not f["replacement"]:
            continue
        case = plan.cases[int(f["requirement"][1:])-1]
        name = signature(data, case.steps[f["step"]-1])
        if (folder / name).is_file():
            matches.append(f["key"])
    return matches


def remember(root: Path, run_id: str, sha256: str, key: str, forget: bool = False):
    from .runner import load_archived_plan
    from .evidence import digest
    source, plan = load_archived_plan(root, run_id)
    if source["plan_sha256"] != sha256 or source["id"] != run_id:
        raise WorkbenchError("运行编号或摘要不匹配")
    choices = {f["key"]: f for f in inspect_plan(plan)["findings"] if f["replacement"]}
    if key not in choices:
        raise WorkbenchError("不支持记录该项")
    f = choices[key]
    matched = any(r["step"] == f["step"] and r["requirement"] == f["requirement"] and r["code"] == "weak"
                  for r in diagnose(source))
    if not forget:
        try:
            path = root / run_id
            valid = f"{digest(path / 'result.json')}  result.json" in (path / "manifest.sha256").read_text().splitlines()
        except OSError:
            valid = False
        if not matched or not valid or source["state"] != "completed":
            raise WorkbenchError("只能确认归档中有实际差异的通过项")
    directory = root / ".review-history"
    if directory.is_symlink() or directory.resolve().parent != root.resolve():
        raise WorkbenchError("历史目录无效")
    directory.mkdir(exist_ok=True)
    step = plan.cases[int(f["requirement"][1:])-1].steps[f["step"]-1]
    path = directory / signature(source, step)
    if forget:
        path.unlink(missing_ok=True)
    else:
        try:
            with path.open("xb"):
                pass
        except FileExistsError:
            pass
    return {"remembered": not forget}
