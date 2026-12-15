from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path

from playwright.async_api import Browser, Error as BrowserError, Locator as BrowserLocator, Page, expect
from pydantic import ValidationError

from .browser import (
    capture, check_page, isolated_context, locate, observe, open_browser, open_page,
    require_supported_control, single,
)
from .demo import serve_demo
from .evidence import FINAL_STATES, RUN_ID, Run, digest, write_json
from .planning import ModelSettings, Planner, explore_page, generate_plan
from .schema import (
    ASSERT_MS, EXECUTION_SECONDS, FLOW_SECONDS, Plan, Requirement, Step, Target, WorkbenchError, error_text, origin_of,
)

log = logging.getLogger(__name__)


def friendly_error(exc: Exception) -> str:
    if isinstance(exc, WorkbenchError):
        return str(exc)
    if isinstance(exc, ValidationError):
        return error_text(exc.errors(include_input=False, include_url=False)[0])
    if isinstance(exc, BrowserError):
        text = str(exc)
        if "Executable doesn't exist" in text or "playwright install" in text:
            return "找不到 Chromium 或 Microsoft Edge，请运行 uv run --locked playwright install chromium"
        if match := re.search(r"\b(?:ERR|NS_ERROR)_[A-Z_]+\b", text):
            return f"浏览器请求失败（{match.group()}）"
        if "timeout" in text.lower():
            return "等待页面或控件响应超时"
        return "浏览器无法完成操作，请检查页面、定位器或执行轨迹"
    if isinstance(exc, OSError):
        return "无法读写运行证据，请检查运行目录和剩余空间"
    return f"运行发生异常（{type(exc).__name__}）"


async def _actual(step: Step, element: BrowserLocator) -> object:
    if step.op == "assert_count":
        return await element.count()
    if not await single(element, must_exist=False):
        return False if step.op == "assert_visible" else "控件不存在"
    if step.op == "assert_visible":
        return await element.is_visible()
    if step.op == "assert_checked":
        return await element.is_checked(timeout=ASSERT_MS)
    if step.op == "assert_enabled":
        return await element.is_enabled(timeout=ASSERT_MS)
    if step.op == "assert_value":
        return (await element.input_value(timeout=ASSERT_MS))[:600]
    if step.op == "assert_attr":
        return await element.get_attribute(step.attribute, timeout=ASSERT_MS)
    return (await element.inner_text(timeout=ASSERT_MS)).strip()[:600]


async def _assert_step(step: Step, element: BrowserLocator) -> tuple[bool, object]:
    if step.op != "assert_count":
        await single(element, must_exist=step.op != "assert_visible")
    if step.op in {"assert_value", "assert_attr"}:
        await require_supported_control(element)
    check = expect(element)
    passed = True
    try:
        if step.op == "assert_visible":
            await (check.to_be_visible(timeout=ASSERT_MS) if step.value else check.to_be_hidden(timeout=ASSERT_MS))
        elif step.op == "assert_count":
            await check.to_have_count(step.value, timeout=ASSERT_MS)
        elif step.op == "assert_checked":
            await check.to_be_checked(checked=step.value, timeout=ASSERT_MS)
        elif step.op == "assert_enabled":
            await (check.to_be_enabled(timeout=ASSERT_MS) if step.value else check.to_be_disabled(timeout=ASSERT_MS))
        elif step.op == "assert_value":
            await check.to_have_value(step.value, timeout=ASSERT_MS)
        elif step.op == "assert_text":
            await check.to_have_text(step.value, timeout=ASSERT_MS)
        elif step.op == "assert_contains":
            await check.to_contain_text(step.value, timeout=ASSERT_MS)
        elif step.op == "assert_attr":
            await check.to_have_attribute(step.attribute, step.value, timeout=ASSERT_MS)
    except AssertionError:
        passed = False
    # A locator that became ambiguous while waiting is an execution error.
    return passed, await _actual(step, element)


async def _execute_step(page: Page, target: Target, step: Step) -> tuple[str, object]:
    if step.op == "reload":
        return "passed", f"页面已刷新（HTTP {await check_page(page, target, reload=True)}）"
    element = locate(page, step.locator)
    if step.is_assertion:
        passed, actual = await _assert_step(step, element)
        return ("passed" if passed else "failed"), actual
    await single(element)
    await require_supported_control(element)
    if step.op == "fill":
        await element.fill(step.value)
    elif step.op == "click":
        await element.click()
    elif step.op == "check":
        await element.check()
    elif step.op == "uncheck":
        await element.uncheck()
    elif step.op == "select":
        await element.select_option(label=step.value)
    elif step.op == "press":
        await element.press(step.value)
    if origin_of(page.url) != target.base_url:
        raise WorkbenchError("浏览器试图离开目标页面")
    return "passed", "操作完成"


async def _save_screenshot(page: Page, path: Path) -> bool:
    try:
        await capture(page, path)
        return path.is_file() and path.stat().st_size > 0
    except (BrowserError, OSError):
        return False


async def _execute_case(browser: Browser, target: Target, plan_case, case: dict, run: Run) -> None:
    directory = run.path / "evidence" / case["id"]
    directory.mkdir(parents=True, exist_ok=True)
    context = await isolated_context(browser, target)
    tracing_started = False
    finished = False
    try:
        await context.tracing.start(screenshots=True, snapshots=True, sources=False)
        tracing_started = True
        page = await open_page(context)
        try:
            await check_page(page, target)
        except (WorkbenchError, BrowserError) as exc:
            case["status"] = "error"
            case["message"] = friendly_error(exc)
            await _save_screenshot(page, directory / "start.png")
        else:
            initial = directory / "start.png"
            if await _save_screenshot(page, initial):
                case["initial"] = initial.relative_to(run.path).as_posix()
            for i, (step, item) in enumerate(zip(plan_case.steps, case["steps"], strict=True), 1):
                try:
                    item["status"], item["actual"] = await _execute_step(page, target, step)
                    if item["status"] == "failed":
                        item["message"] = "实际结果不符合断言"
                except (WorkbenchError, BrowserError) as exc:
                    item["status"] = "error"
                    item["message"] = friendly_error(exc)
                image = directory / f"step-{i:02}.png"
                if await _save_screenshot(page, image):
                    item["before"] = case.get("initial") if i == 1 else case["steps"][i - 2]["screenshot"]
                    item["screenshot"] = image.relative_to(run.path).as_posix()
                else:
                    item["status"] = "error"
                    item["message"] = (item["message"] + "。截图留存失败").lstrip("。")
                run.persist()
                if item["status"] != "passed":
                    case["status"] = item["status"]
                    case["message"] = f"第 {i} 步 · {item['message']}"
                    break
            else:
                case["status"] = "passed"
                case["message"] = "全部断言满足"
        finished = True
    finally:
        trace = directory / "trace.zip"
        if tracing_started:
            try:
                await asyncio.wait_for(context.tracing.stop(path=str(trace)), timeout=12)
                if trace.is_file() and trace.stat().st_size:
                    case["trace"] = trace.relative_to(run.path).as_posix()
            except (BrowserError, OSError, TimeoutError):
                pass
        try:
            await context.close()
        except BrowserError:
            pass
        if finished and case["trace"] is None:
            case["status"] = "error"
            case["message"] = (case["message"] + "。浏览器轨迹留存失败").lstrip("。")
        run.persist()


async def _plan_for_target(
    browser: Browser, target: Target, requirements: list[Requirement], run: Run,
    model: ModelSettings, explore: bool, workflow: bool,
) -> Plan:
    planner = Planner(model, run.data["model_calls"])
    run.stage("observe", "active", "读取页面结构和业务控件")
    context = await isolated_context(browser, target)
    try:
        page = await open_page(context)
        await check_page(page, target)
        initial = await observe(page)
        snapshot = initial
        write_json(run.path / "observation.json", {"initial": initial})
        run.stage("observe", "done", f"记录 {len(initial['catalog'])} 个候选定位器")
        if explore:
            run.stage("explore", "active", "使用测试样本观察动态控件")
            try:
                snapshot, actions = await explore_page(planner, requirements, page, target, initial)
                run.stage("explore", "done", f"完成 {actions} 个探索操作")
            except (WorkbenchError, BrowserError, ValidationError) as exc:
                run.stage("explore", "skipped", "继续使用初始观察。" + friendly_error(exc))
            write_json(run.path / "observation.json", {"initial": initial, "planning": snapshot})
        else:
            run.stage("explore", "skipped", "未启用动态控件探索")
    finally:
        await context.close()
    run.stage("plan", "active", "按每批两条需求生成并校验计划")
    # Exploration leaves sample data behind; tell the planner what a fresh case actually starts from.
    if workflow:
        from .workflow import run_graph
        return await run_graph(planner, requirements, snapshot, initial if snapshot is not initial else None, run)
    return await generate_plan(planner, requirements, snapshot, start=initial if snapshot is not initial else None)


async def run_acceptance(
    run: Run, target: Target, requirements: list[Requirement], *,
    plan: Plan | None = None, model: ModelSettings | None = None, preview: bool = False,
    explore: bool = False, headed: bool = False, workflow: bool = False,
) -> dict:
    run.data["state"] = "running"
    run.persist()
    state = "completed"
    message = ""
    try:
        async with asyncio.timeout(FLOW_SECONDS):
            async with open_browser(target, headed=headed) as browser:
                if plan is None:
                    if model is None:
                        raise WorkbenchError("请先配置兼容 Chat Completions 的模型服务")
                    plan = await _plan_for_target(browser, target, requirements, run, model, explore, workflow)
                    run.stage("plan", "done", "计划通过结构和覆盖校验")
                else:
                    run.stage("observe", "skipped", "使用已有验收计划")
                    run.stage("explore", "skipped", "原样执行已有步骤")
                    run.stage("plan", "done", "已载入并校验计划")
                run.save_plan(plan)
                if preview:
                    state = "planned"
                    message = "计划已保存，审阅后可执行"
                    run.stage("execute", "skipped", "等待执行")
                else:
                    run.stage("execute", "active", "逐条在独立浏览器上下文中运行")
                    async with asyncio.timeout(EXECUTION_SECONDS):
                        for planned, case in zip(plan.cases, run.data["cases"], strict=True):
                            run.stage("execute", "active", f"正在执行 {case['id']}")
                            await _execute_case(browser, target, planned, case, run)
                    run.stage("execute", "done", "验收用例执行完毕")
    except asyncio.CancelledError:
        state, message = "cancelled", "已取消运行，未完成的步骤未计入通过"
    except TimeoutError:
        state, message = "timeout", "超出运行时间预算，未完成的步骤未计入通过"
    except (WorkbenchError, BrowserError, OSError, ValidationError) as exc:
        state, message = "error", friendly_error(exc)
    except Exception as exc:
        log.error("Unexpected run error: %s", type(exc).__name__)
        state, message = "error", friendly_error(exc)
    run.finish(state, message)
    return run.data


def load_archived_plan(runs: Path, run_id: str) -> tuple[dict, Plan]:
    """Return an archived run's record and plan, refusing anything whose plan no longer matches its hash."""
    if not RUN_ID.fullmatch(run_id):
        raise WorkbenchError("请输入工作台返回的原始运行编号")
    directory = (runs / run_id).resolve()
    if directory.parent != runs.resolve():
        raise WorkbenchError("只能复验本工作台生成的计划")
    plan_path = directory / "plan.json"
    try:
        result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
        if result["state"] not in FINAL_STATES or result["plan_sha256"] != digest(plan_path):
            raise WorkbenchError("原计划尚未归档或文件已修改")
        return result, Plan.model_validate_json(plan_path.read_bytes())
    except (KeyError, ValueError, OSError):
        raise WorkbenchError("没有找到可执行的原始验收计划") from None


async def replay_run(runs: Path, run_id: str, variant: str | None = None, *, headed: bool = False) -> Run:
    """Execute an archived plan again: on the built-in board for demo runs, otherwise on the recorded target."""
    result, plan = load_archived_plan(runs, run_id)
    requirements = [case.requirement for case in plan.cases]
    if result["variant"]:
        variant = variant or result["variant"]
        if result["variant"] in {"counter", "normal"} and variant in {"counter", "normal"}:
            with serve_demo() as origin:
                target = Target(base_url=origin, start_path=f"/{variant}/index.html")
                run = Run(runs, target, requirements, "replay", source_id=run_id, variant=variant)
                await run_acceptance(run, target, requirements, plan=plan, headed=headed)
            return run
        if variant not in {"broken", "fixed"} or result["variant"] not in {"broken", "fixed"}:
            raise WorkbenchError("内置看板只有交付版 broken 和修复版 fixed")
        # The board only lives for the duration of this replay, as it does for acceptance_demo.
        with serve_demo() as origin:
            target = Target(base_url=origin, start_path=f"/{variant}")
            run = Run(runs, target, requirements, "replay", source_id=run_id, variant=variant)
            await run_acceptance(run, target, requirements, plan=plan, headed=headed)
        return run
    if variant is not None:
        raise WorkbenchError("交付版或修复版只适用于内置看板")
    target = Target.model_validate(result["target"])
    run = Run(runs, target, requirements, "replay", source_id=run_id)
    await run_acceptance(run, target, requirements, plan=plan, headed=headed)
    return run
