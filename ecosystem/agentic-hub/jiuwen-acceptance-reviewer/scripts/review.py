"""Review a local acceptance plan. Standard library only, no execution of test steps."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ACTIONS = {"click", "check", "uncheck", "fill", "press", "select", "reload"}
ASSERTS = {"assert_text", "assert_contains", "assert_checked", "assert_enabled",
           "assert_attr", "assert_visible", "assert_count", "assert_value"}
MAX_BYTES = 2 * 1024 * 1024


def example(value):
    """Return a different string that satisfies a literal contains check."""
    if re.match(r"\d", value):
        return "1" + value
    if re.search(r"\d$", value):
        return value + ("1" if "." in value else "0")
    if re.search(r"\d|已|未|待|成功|完成|通过|有效|合格|正常|可用", value):
        return "并非" + value
    if re.fullmatch(r"paid|available|active|valid|complete|approved|locked", value, re.I):
        return ("in" if value.lower() in {"active", "valid", "complete"} else "un") + value
    return None


def validate(step, where):
    if not isinstance(step, dict) or not isinstance(step.get("op"), str):
        raise ValueError(where + " 的 op 必须为字符串")
    op, val = step["op"], step.get("value")
    if op not in ACTIONS | ASSERTS:
        raise ValueError(where + " 的操作类型不受支持")
    if op in {"assert_checked", "assert_enabled", "assert_visible"} and type(val) is not bool:
        raise ValueError(where + " 需要布尔值")
    if op == "assert_count" and (type(val) is not int or val < 0):
        raise ValueError(where + " 需要非负整数")
    if op in {"assert_contains", "assert_text", "assert_attr", "assert_value",
              "fill", "select", "press"} and not isinstance(val, str):
        raise ValueError(where + " 需要文本值")
    if op == "assert_contains" and not val.strip():
        raise ValueError(where + " 不应使用空子串")
    if isinstance(val, str) and len(val) > 4096:
        raise ValueError(where + " 文本超过 4096 字符")


def review(plan):
    if not isinstance(plan, dict) or type(plan.get("schema_version", 1)) is not int or plan.get("schema_version", 1) != 1:
        raise ValueError("需要版本 1 的 JSON 对象")
    cases = plan.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 200:
        raise ValueError("cases 应含 1 至 200 条用例")
    seen, findings, matrix = set(), [], []
    for n, case in enumerate(cases, 1):
        req = case.get("requirement") if isinstance(case, dict) else None
        if not isinstance(req, dict):
            raise ValueError(f"第 {n} 条缺少 requirement 对象")
        rid, desc, steps = req.get("id"), req.get("text"), case.get("steps")
        if not isinstance(rid, str) or not re.fullmatch(r"[\w.-]{1,64}", rid) or rid in seen:
            raise ValueError(f"第 {n} 条编号重复或不合法")
        seen.add(rid)
        if not isinstance(desc, str) or not desc.strip() or len(desc) > 4096:
            raise ValueError(rid + " 缺少需求文本或文本过长")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
            raise ValueError(rid + " 应含 1 至 100 步")
        last = 0
        for i, step in enumerate(steps, 1):
            validate(step, f"{rid} 第 {i} 步")
            if step["op"] in ACTIONS:
                last = i
        checks = steps[last:]
        after = [s["op"] for s in checks]
        start = len(findings)

        def flag(i, code, advice, **details):
            findings.append(dict(id=rid, step=i, code=code, advice=advice, **details))

        if not checks:
            flag(last, "tail", "在最后一次操作后补查最终业务状态。")
        if re.search(r"仅显示|只显示|筛选|过滤|filter|only show", desc, re.I) and not any(
                s["op"] == "assert_count" or (s["op"] == "assert_visible" and s["value"] is False)
                for s in checks):
            flag(last or 1, "exclusion", "加一条不符合条件的数据，检查其不可见或核对结果总数。")
        if re.search(r"勾选状态|标记为已完成|已勾选|取消勾选|checkbox", desc, re.I) and not any(
                op in {"assert_checked", "assert_attr"} for op in after):
            flag(last or 1, "checked", "检查控件的实际勾选状态，避免只看标签。")
        provided = [s["value"] for s in steps if s["op"] == "fill"]
        for i, step in enumerate(steps, 1):
            if step["op"] != "assert_contains" or step["value"] in provided:
                continue
            val = step["value"]
            other = example(val)
            if other is None:
                continue
            exact = any(left + val + right in desc for left, right in ("“”", "‘’", "「」", "『』", '""', "''"))
            exact = exact and not re.search(r"包含|片段|部分|contains?", desc, re.I)
            flag(i, "substring", "核实为独立字段后可改用 assert_text。" if exact else
                 "核对定位范围及预期是否完整。允许子串时保留原检查。",
                 expected=val, counterexample=other, candidate="assert_text" if exact else None)
        matrix.append(dict(id=rid, steps=len(steps), last_action=last, final_checks=after,
                           risks=len(findings) - start))
    return dict(mode="static_review", cases=len(cases), matrix=matrix, findings=findings)


def unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("JSON 对象含重复字段")
    return obj


def main():
    cli = argparse.ArgumentParser(description="只读验收用例审查。输出 JSON，不执行计划。")
    cli.add_argument("plan", type=Path, help="单个本地 UTF-8 JSON 计划")
    args = cli.parse_args()
    try:
        if not args.plan.is_file() or args.plan.suffix.lower() != ".json":
            raise ValueError("请选择本地 .json 文件")
        with args.plan.open("rb") as source:
            raw = source.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("输入超过 2 MiB")
        result = review(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique))
        result["sha256"] = hashlib.sha256(raw).hexdigest()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, RecursionError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
