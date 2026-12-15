from __future__ import annotations

import hashlib
import html
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import __version__
from .coach import diagnose, probes, recall
from .review import inspect_plan, issue_markdown
from .schema import Plan, Requirement, Target

STAGES = {
    "observe": "观察页面", "explore": "探索控件", "plan": "生成计划", "execute": "执行验收", "report": "归档证据",
}
RUN_ID = re.compile(r"\d{8}T\d{6}-[0-9a-f]{10}")
STATUSES = {"passed": "通过", "failed": "未通过", "error": "执行异常", "not_run": "未执行"}
FINAL_STATES = {"completed", "planned", "error", "cancelled", "timeout"}
LABELS = {
    "fill": "填写", "click": "点击", "check": "勾选", "uncheck": "取消勾选", "select": "选择",
    "press": "按键", "reload": "刷新页面", "assert_visible": "检查可见性", "assert_count": "检查数量",
    "assert_text": "检查文本", "assert_contains": "检查包含文本", "assert_value": "检查输入值",
    "assert_checked": "检查勾选状态", "assert_enabled": "检查可用状态", "assert_attr": "检查属性",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_text(path: Path, content: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(content, encoding="utf-8", newline="\n")
    temporary.replace(path)


def write_json(path: Path, data: object) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


class Run:
    def __init__(
        self, root: Path, target: Target, requirements: list[Requirement], mode: str, *,
        source_id: str | None = None, variant: str | None = None,
    ):
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:10]
        self.path = root / run_id
        self.path.mkdir(parents=True)
        self.started = time.monotonic()
        self.data = {
            "id": run_id, "target": target.model_dump(), "mode": mode, "state": "queued", "verdict": "not_run",
            "source_id": source_id, "variant": variant, "queued_at": _now(), "finished_at": None,
            "elapsed_seconds": 0, "message": "", "plan_sha256": None,
            "stages": {key: {"status": "pending", "detail": ""} for key in STAGES},
            "model_calls": [], "notes": [],
            "cases": [
                {"id": req.id, "text": req.text, "status": "not_run", "steps": [], "message": "", "trace": None}
                for req in requirements
            ],
        }
        self.persist()

    def persist(self) -> None:
        self.data["elapsed_seconds"] = round(time.monotonic() - self.started, 2)
        cases = self.data["cases"]
        self.data["summary"] = {key: sum(case["status"] == key for case in cases) for key in STATUSES}
        write_json(self.path / "result.json", self.data)

    def stage(self, name: str, status: str, detail: str = "") -> None:
        self.data["stages"][name] = {"status": status, "detail": detail}
        self.persist()

    def save_plan(self, plan: Plan) -> None:
        path = self.path / "plan.json"
        write_json(path, plan.model_dump(exclude_none=True))
        self.data["plan_sha256"] = digest(path)
        self.data["review"] = inspect_plan(plan)
        self.data["review"]["probes"] = {k: v[0] for k, v in probes(plan).items()}
        self.data["review"]["recalled"] = recall(self.path.parent, self.data, plan)
        write_json(self.path / "review.json", self.data["review"])
        for case, result in zip(plan.cases, self.data["cases"], strict=True):
            result["steps"] = [
                {
                    "op": step.op, "label": LABELS[step.op], "locator": step.locator.model_dump(exclude_none=True)
                    if step.locator else None, "expected": step.value,
                    "attribute": step.attribute, "actual": None, "status": "not_run", "screenshot": None, "message": "",
                }
                for step in case.steps
            ]
        self.persist()

    def finish(self, state: str, message: str = "") -> None:
        if self.data.get("review"):
            self.data["diagnosis"] = diagnose(self.data)
        self.data["state"] = state
        self.data["message"] = message
        self.data["finished_at"] = _now()
        self.data["verdict"] = "not_run"
        if state == "completed":
            statuses = {case["status"] for case in self.data["cases"]}
            self.data["verdict"] = next(status for status in ("error", "not_run", "failed", "passed") if status in statuses)
        elif state == "error":
            self.data["verdict"] = "error"
        for key, stage in self.data["stages"].items():
            if stage["status"] == "active":
                self.data["stages"][key] = {"status": "error", "detail": message}
            elif stage["status"] == "pending":
                self.data["stages"][key] = {"status": "skipped", "detail": ""}
        self.data["stages"]["report"] = {"status": "done", "detail": "已归档本轮结果"}
        self.persist()
        try:
            write_json(self.path / "model.json", self.data["model_calls"])
            if self.data["summary"]["failed"] or self.data["summary"]["error"]:
                write_text(self.path / "issues.md", issue_markdown(self.data))
            write_text(self.path / "report.html", report_html(self.data))
            files = sorted(p for p in self.path.rglob("*") if p.is_file() and p.name != "manifest.sha256")
            write_text(self.path / "manifest.sha256", "".join(
                f"{digest(p)}  {p.relative_to(self.path).as_posix()}\n" for p in files
            ))
        except OSError:
            self.data["state"] = self.data["verdict"] = "error"
            self.data["message"] = "报告或证据清单写入失败，请检查运行目录"
            self.data["stages"]["report"] = {"status": "error", "detail": self.data["message"]}
            self.persist()



MODES = {"demo": "看板验收", "audit": "项目验收", "plan": "计划预览", "replay": "计划复验"}
VARIANTS = {"counter": "TodoMVC 计数注错", "normal": "TodoMVC 原版", "broken": "交付版", "fixed": "修复版"}
_BOOLEAN_TEXT = {
    "assert_visible": ("不可见", "可见"), "assert_checked": ("未勾选", "已勾选"), "assert_enabled": ("不可用", "可用"),
}
_ICON_PATHS = {
    "passed": "M5 12.5l4.5 4.5L19 7.5", "failed": "M7 7l10 10M17 7L7 17", "error": "M12 7v6.5M12 17.2h.01",
    "not_run": "M7.5 12h9", "plan": "M8 7.5h8M8 12h8M8 16.5h5",
}


def _icon(tone: str) -> str:
    return f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{_ICON_PATHS[tone]}"/></svg>'


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def _describe(op: str, value: object) -> str:
    """Readable text for an expected or observed value. The caller escapes it."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return _BOOLEAN_TEXT.get(op, ("否", "是"))[value]
    if op == "assert_count" and isinstance(value, int):
        return f"{value} 个"
    text = str(value)
    if not text:
        return "〈空文本〉"
    if not text.strip():
        return f"〈{len(text)} 个空白字符〉"
    return text


def _selector_text(selector: dict) -> str:
    value = selector["value"]
    return {
        "role": f"{value}「{selector.get('name')}」", "text": f"文本「{value}」",
        "label": f"标签「{value}」", "placeholder": f"占位「{value}」",
    }.get(selector["by"], value)


def _locator_text(locator: dict | None) -> str:
    if not locator:
        return ""
    text = _selector_text(locator["selector"])
    if locator.get("has_text"):
        text += f"（含「{locator['has_text']}」）"
    if not locator.get("within"):
        return text
    scope = _selector_text(locator["within"])
    if locator.get("within_text"):
        scope += f"（含「{locator['within_text']}」）"
    return f"{scope} › {text}"


def _local_time(value: str | None) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return value


def _tone(data: dict) -> str:
    if data["state"] == "planned":
        return "plan"
    if data["state"] == "timeout":
        return "error"
    return data["verdict"]


def _state_label(data: dict) -> str:
    return {
        "planned": "计划待审阅", "cancelled": "已取消", "timeout": "已超时",
    }.get(data["state"], STATUSES[data["verdict"]])


def _link(path: str | None, title: str) -> str:
    return f'<a href="{_e(path)}">{_e(title)}</a>' if path else ""


def _verdict_html(data: dict) -> str:
    summary = data["summary"]
    total = len(data["cases"])
    tone = _tone(data)
    if data["state"] == "planned":
        steps = sum(len(case["steps"]) for case in data["cases"])
        description = f"{total} 条需求，共 {steps} 个步骤，审阅后可执行"
    elif data["state"] == "completed":
        description = f"{total} 条需求中 {summary['passed']} 条通过" + "".join(
            f"，{summary[key]} 条{STATUSES[key]}" for key in ("failed", "error", "not_run") if summary[key]
        )
    else:
        description = data["message"] or "本轮没有完整执行"
    score = "" if data["state"] == "planned" else (
        f'<span class="score"><b>{summary["passed"]}</b> / {total} 通过</span>'
    )
    meter = "".join(
        f'<span class="tone-{key}" style="flex-grow:{summary[key]}" title="{STATUSES[key]} {summary[key]}"></span>'
        for key in STATUSES if summary[key]
    )
    legend = "".join(
        f'<li class="tone-{key}{"" if summary[key] else " zero"}">{STATUSES[key]} <b>{summary[key]}</b></li>'
        for key in STATUSES
    )
    return (
        f'<section class="verdict tone-{tone}"><div class="verdict-main">'
        f'<span class="verdict-icon">{_icon(tone)}</span>'
        f'<div><strong>{_e(_state_label(data))}</strong><span>{_e(description)}</span></div>{score}</div>'
        + ("" if data["state"] == "planned" else f'<div class="meter">{meter}</div><ul class="legend">{legend}</ul>')
        + "</section>"
    )


def _values_html(step: dict) -> str:
    op = step["op"]
    if op.startswith("assert_"):
        prefix = f"{step['attribute']} " if step.get("attribute") else ""
        expected = f'<span>{_e(prefix)}预期 <b>{_e(_describe(op, step["expected"]))}</b></span>'
        actual = "" if step["actual"] is None else f'<span>实测 <b>{_e(_describe(op, step["actual"]))}</b></span>'
        return expected + actual
    if op in {"fill", "select", "press"}:
        name = {"fill": "输入", "select": "选择", "press": "按键"}[op]
        return f'<span>{name} <b>{_e(_describe(op, step["expected"]))}</b></span>'
    if op == "reload" and step["actual"]:
        return f"<span>{_e(step['actual'])}</span>"
    return ""


def _step_html(index: int, step: dict, planned: bool) -> str:
    tone = "plan" if planned else step["status"]
    status = "" if planned else f'<span class="status">{STATUSES[step["status"]]}</span>'
    target = f'<code>{_e(_locator_text(step["locator"]))}</code>' if step["locator"] else ""
    message = (
        f'<div class="note">{_e(step["message"])}</div>' if step["message"] and step["status"] != "passed" else ""
    )
    shot = (_link(step.get("before"), "前") + " " + _link(step["screenshot"], "后")
            if step.get("before") else _link(step["screenshot"], "截图"))
    return (
        f'<tr class="tone-{tone}"><td class="no">{index}</td>'
        f'<td><strong>{_e(step["label"])}</strong> {target}<div class="values">{_values_html(step)}</div>{message}</td>'
        f'<td class="state">{status}</td><td class="shot-link">{shot}</td></tr>'
    )


def _failure_html(case: dict) -> str:
    for index, step in enumerate(case["steps"], 1):
        if step["status"] not in {"failed", "error"}:
            continue
        op = step["op"]
        rows = []
        if op.startswith("assert_"):
            rows.append(("预期", _describe(op, step["expected"]), ""))
            if step["actual"] is not None:
                rows.append(("实测", _describe(op, step["actual"]), "bad"))
        elif step["expected"] is not None:
            rows.append(("输入", _describe(op, step["expected"]), ""))
        if step["message"]:
            rows.append(("说明", step["message"], ""))
        details = "".join(f'<dt>{name}</dt><dd class="{style}">{_e(value)}</dd>' for name, value, style in rows)
        target = f'<code>{_e(_locator_text(step["locator"]))}</code>' if step["locator"] else ""
        verb = "无法完成" if step["status"] == "error" else "未满足"
        image = (
            f'<a class="shot" href="{_e(step["screenshot"])}"><img src="{_e(step["screenshot"])}" '
            f'alt="{_e(case["id"])} 第 {index} 步截图" loading="lazy"></a>' if step["screenshot"] else ""
        )
        return (
            f'<div class="failure tone-{step["status"]}"><div><h4>第 {index} 步 · {_e(step["label"])}{verb}</h4>'
            f"{target}<dl>{details}</dl></div>{image}</div>"
        )
    return ""


def _case_html(case: dict, planned: bool) -> str:
    tone = "plan" if planned else case["status"]
    badge = f"{len(case['steps'])} 步" if planned else STATUSES[case["status"]]
    failure = "" if planned else _failure_html(case)
    message = "" if failure or not case["message"] else f'<p class="message">{_e(case["message"])}</p>'
    rows = "".join(_step_html(i, step, planned) for i, step in enumerate(case["steps"], 1))
    table = (
        f'<div class="table"><table><thead><tr><th>#</th><th>步骤</th><th>结果</th><th>证据</th></tr></thead>'
        f"<tbody>{rows}</tbody></table></div>" if rows else ""
    )
    trace = f'<p class="trace">{_link(case["trace"], "下载执行轨迹（Playwright Trace）")}</p>' if case["trace"] else ""
    return (
        f'<section class="case tone-{tone}"><header><span class="icon">{_icon(tone)}</span>'
        f'<span class="id">{_e(case["id"])}</span><h3>{_e(case["text"])}</h3><span class="badge">{badge}</span></header>'
        f"{failure}{message}{table}{trace}</section>"
    )


_REPORT_CSS = """
:root{color-scheme:light;--bg:#f4f6f9;--surface:#fff;--surface-2:#f8fafc;--surface-3:#eef2f7;--border:#e2e8f0;
--text:#0f1b2d;--muted:#536276;--subtle:#8391a5;--brand:#2f5ae0;--brand-text:#2448b8;--brand-wash:#eef3ff;--brand-line:#c7d6fb;
--passed:#13805a;--passed-wash:#e8f6ef;--passed-line:#bfe4d0;--failed:#c43a31;--failed-wash:#fdeeec;--failed-line:#f3c6c0;
--error:#a65f00;--error-wash:#fff4e0;--error-line:#f1d5a4;--not_run:#6b7a8f;--not_run-wash:#eef1f5;--not_run-line:#d7dee8;
--on-tone:#fff;--mono:ui-monospace,"Cascadia Mono",Consolas,monospace;
font:14px/1.6 Inter,"Segoe UI","PingFang SC","Microsoft YaHei UI","Microsoft YaHei",system-ui,sans-serif;color:var(--text);background:var(--bg)}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#0b0f15;--surface:#121821;--surface-2:#161d27;--surface-3:#1d2631;
--border:#243040;--text:#e6ecf4;--muted:#9eabbd;--subtle:#718096;--brand:#4a72ec;--brand-text:#a3bbff;--brand-wash:#18233d;
--brand-line:#2c3f6b;--passed:#4cc38a;--passed-wash:#0f271d;--passed-line:#1f4a36;--failed:#f07b70;--failed-wash:#2c1513;
--failed-line:#5a2723;--error:#e7a447;--error-wash:#2a1f10;--error-line:#56401d;--not_run:#8d9aac;--not_run-wash:#1b222c;
--not_run-line:#2d3745;--on-tone:#0b0f15}}
.tone-passed{--tone:var(--passed);--tone-wash:var(--passed-wash);--tone-line:var(--passed-line)}
.tone-failed{--tone:var(--failed);--tone-wash:var(--failed-wash);--tone-line:var(--failed-line)}
.tone-error{--tone:var(--error);--tone-wash:var(--error-wash);--tone-line:var(--error-line)}
.tone-not_run{--tone:var(--not_run);--tone-wash:var(--not_run-wash);--tone-line:var(--not_run-line)}
.tone-plan{--tone:var(--brand);--tone-wash:var(--brand-wash);--tone-line:var(--brand-line)}
*{box-sizing:border-box}body{margin:0}main{max-width:1000px;margin:0 auto;padding:32px 20px 48px}
h1,h2,h3,h4,p{margin:0}a{color:var(--brand-text)}code{font:12px/1.6 var(--mono);color:var(--muted);background:var(--surface-3);
padding:1px 6px;border-radius:5px;overflow-wrap:anywhere}
.brand{color:var(--subtle);font-size:12.5px;font-weight:600;letter-spacing:.02em}
h1{font-size:22px;line-height:1.35;margin:4px 0 2px;letter-spacing:-.01em}.meta{color:var(--muted);font-size:13px;overflow-wrap:anywhere}
.verdict{margin:20px 0 12px;padding:16px 18px 14px;border:1px solid var(--tone-line);border-radius:12px;
background:linear-gradient(180deg,var(--tone-wash),var(--surface) 160%)}
.verdict-main{display:flex;align-items:center;gap:14px}.verdict-main>div{min-width:0}
.verdict-icon{display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:50%;background:var(--tone);
color:var(--on-tone)}
svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2.6;stroke-linecap:round;stroke-linejoin:round}
.verdict strong{display:block;color:var(--tone);font-size:18px;line-height:1.35}.verdict-main div span,.score{color:var(--muted);font-size:13px}
.score{margin-left:auto;white-space:nowrap}.score b{color:var(--text);font-size:28px}
.meter{display:flex;gap:2px;height:8px;margin:14px 0 10px;overflow:hidden;border-radius:99px;background:var(--surface-3)}
.meter span{background:var(--tone)}
.legend{list-style:none;display:flex;flex-wrap:wrap;gap:4px 18px;margin:0;padding:0;color:var(--muted);font-size:12.5px}
.legend li::before{content:"";display:inline-block;width:8px;height:8px;margin-right:6px;border-radius:2px;background:var(--tone)}
.legend b{color:var(--text)}.legend .zero{opacity:.5}
.files{display:flex;flex-wrap:wrap;gap:6px 16px;margin:0 0 24px;font-size:13px;color:var(--muted)}
.files .hash{font:12px var(--mono);overflow-wrap:anywhere}
h2{font-size:14px;margin:0 0 10px}
.case{margin:0 0 12px;padding:0 0 4px;border:1px solid var(--border);border-radius:12px;background:var(--surface);break-inside:avoid}
.case.tone-failed,.case.tone-error{border-color:var(--tone-line)}
.case>header{display:grid;grid-template-columns:24px 30px minmax(0,1fr) auto;gap:10px;align-items:center;padding:12px 16px}
.case .icon{display:grid;place-items:center;width:22px;height:22px;border-radius:50%;background:var(--tone-wash);color:var(--tone)}.case .icon svg{width:12px;height:12px;stroke-width:3}
.case .id{color:var(--subtle);font:600 12px var(--mono)}.case h3{font-size:14px;font-weight:600;line-height:1.55}
.badge{color:var(--tone);font-size:12px;font-weight:600;white-space:nowrap}
.message{margin:0 16px 10px;color:var(--muted);font-size:13px}
.failure{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:16px;margin:0 16px 12px;padding:12px 14px;
border:1px solid var(--tone-line);border-radius:10px;background:var(--surface-2)}
.failure h4{color:var(--tone);font-size:13px;margin-bottom:6px}
dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:4px 14px;margin:8px 0 0;font-size:13px}
dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}dd.bad{color:var(--failed);font-weight:600}
.shot{display:block;width:240px;overflow:hidden;border:1px solid var(--border);border-radius:8px;background:var(--surface-3)}
.shot img{display:block;width:100%;height:auto}
.table{overflow-x:auto;margin:0 16px}table{width:100%;border-collapse:collapse;font-size:13px}
th{color:var(--muted);font-size:12px;font-weight:600;text-align:left;padding:6px 8px;border-bottom:1px solid var(--border)}
td{padding:8px;border-bottom:1px dashed var(--border);vertical-align:top}tr:last-child td{border-bottom:0}
td.no{width:34px;color:var(--tone);font:600 12px/1.9 var(--mono)}td.state{width:76px;color:var(--tone);font-weight:600;white-space:nowrap}
td.shot-link{width:52px;white-space:nowrap}.values{display:flex;flex-wrap:wrap;gap:2px 14px;margin-top:2px;color:var(--muted)}
.values b{color:var(--text);font-weight:500;overflow-wrap:anywhere}.note{color:var(--tone);font-size:12.5px}
tr.tone-not_run td{color:var(--muted)}.trace{margin:8px 16px 10px;font-size:13px}
footer{margin-top:28px;color:var(--subtle);font-size:12px;text-align:center}
@media (max-width:640px){main{padding:20px 12px 36px}.failure{grid-template-columns:minmax(0,1fr)}.shot{width:100%}.score{display:none}
.case>header{grid-template-columns:22px 26px minmax(0,1fr) auto;gap:8px;padding:10px 12px}.table,.message,.failure{margin-left:12px;margin-right:12px}}
@media print{:root{background:#fff}.case,.verdict{break-inside:avoid}a{color:inherit;text-decoration:none}}
"""


def report_html(data: dict) -> str:
    triage = "".join(
        f"<p><b>{_e(d['requirement'])} · {_e(d['title'])}</b>　{_e(d['evidence'])} {_e(d['advice'])}</p>"
        for d in data.get("diagnosis", []))
    if triage:
        triage = "<h2>诊断线索</h2>" + triage
    planned = data["state"] == "planned"
    url = data["target"]["base_url"] + data["target"]["start_path"]
    title = ("漏检实验" if data.get("variant") == "counter" and data["mode"] == "demo"
             else MODES.get(data["mode"], "验收")) + (f" · {VARIANTS[data['variant']]}" if data.get("variant") else "")
    calls = data["model_calls"]
    tokens = [call["tokens"] for call in calls if isinstance(call.get("tokens"), int)]
    meta = [url, _local_time(data["finished_at"]), f"耗时 {data['elapsed_seconds']} 秒", f"模型调用 {len(calls)} 次"]
    if tokens:
        meta.append(f"{sum(tokens):,} Token")
    files = " · ".join(filter(None, [
        _link("plan.json", "验收计划") if data["plan_sha256"] else "", _link("result.json", "结果 JSON"),
        _link("manifest.sha256", "SHA-256 清单"),
    ]))
    review = data.get("review") or {}
    findings = review.get("findings", [])
    notes = ""
    if review:
        files += " · " + _link("review.json", "审查矩阵")
        if data["summary"]["error"] or data["summary"]["failed"]:
            files += " · " + _link("issues.md", "缺陷单")
        notes = f'<h2>计划审查 · {len(findings)} 项待核对</h2>'
        for f in findings:
            example = "。也会命中 " + str(f["counterexample"]) if f["counterexample"] else ""
            notes += f'<p>{_e(f["requirement"])} · 第 {f["step"]} 步　{_e(f["reason"] + example)}</p>'
        if data.get("revision"):
            notes += f'<p>经确认修改断言，源计划 {_e(data["revision"]["from_sha256"])}</p>'
    if flow := data.get("workflow"):
        notes += "<h2>openJiuwen 工作流</h2><p>" + _e(" → ".join(flow["nodes"])) + "</p>"
        for item in flow.get("objectives", []):
            notes += f'<p>{_e(item["id"])}　{_e(item["goal"])}<br>反例　{_e(item["negative"])}</p>'
        for item in flow.get("opinions", []):
            if item["risk"] or item["suggestion"]:
                notes += f'<p>{_e(item["id"])} 复核意见　{_e(item["risk"])} {_e(item["suggestion"])}</p>'
        if flow.get("warning"):
            notes += "<p>" + _e(flow["warning"]) + "</p>"
    plan_hash = f'<span class="hash">计划 SHA-256 {_e(data["plan_sha256"])}</span>' if data["plan_sha256"] else ""
    source = f'<span>来源 <span class="hash">{_e(data["source_id"])}</span></span>' if data.get("source_id") else ""
    cases = "".join(_case_html(case, planned) for case in data["cases"])
    return (
        '<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">'
        f"<title>验收报告 · {_e(data['id'])}</title><style>{_REPORT_CSS}</style></head><body><main>"
        f'<header><p class="brand">Jiuwen Acceptance · 验收报告</p><h1>{_e(title)}</h1>'
        f'<p class="meta">{" · ".join(_e(item) for item in meta)}</p></header>'
        f"{_verdict_html(data)}<nav class=\"files\">{files}{source}{plan_hash}</nav>{notes}{triage}"
        f"<h2>{'验收计划' if planned else '逐条结果'}</h2>{cases}"
        f"<footer>Jiuwen Acceptance v{_e(__version__)} · 运行编号 {_e(data['id'])}</footer>"
        "</main></body></html>\n"
    )
