from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import sys
import webbrowser
from pathlib import Path
from threading import Event, Timer

import uvicorn
from pydantic import ValidationError

from . import __version__
from .browser import browser_status
from .demo import demo_plan, serve_demo
from .evidence import Run, digest, write_json
from .planning import ModelSettings, load_settings
from .runner import friendly_error, replay_run, run_acceptance
from .schema import Plan, Target, WorkbenchError, parse_requirements


def _target_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--base-url", required=True, help="本机项目地址，例如 http://127.0.0.1:3000")
    parser.add_argument("--start-path", default="/", help="页面路径")
    _output_arguments(parser)


def _output_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"), help="证据目录")
    parser.add_argument("--headed", action="store_true", help="显示执行验收的浏览器窗口")


def _arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jiuwen-acceptance", description="Jiuwen Acceptance 项目验收工作台")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("serve", help="启动本地工作台")
    web.add_argument("--port", type=int, default=8767)
    web.add_argument("--demo-port", type=int, default=8768)
    web.add_argument("--open", action="store_true", help="在默认浏览器打开")
    demo = commands.add_parser("demo", help="使用内置计划验收任务看板")
    demo.add_argument("--variant", choices=("broken", "fixed"), default="broken")
    _output_arguments(demo)
    fixture = commands.add_parser("serve-demo", help="单独启动任务看板供开发调试")
    fixture.add_argument("--port", type=int, default=8768)
    agent = commands.add_parser("agent", help="根据需求生成并执行计划")
    _target_arguments(agent)
    agent.add_argument("--requirements", type=Path, required=True, help="UTF-8 文本，每行一条需求")
    agent.add_argument("--plan-only", action="store_true", help="生成计划并暂停，等待人工审阅")
    agent.add_argument("--workflow", action="store_true", help="用 openJiuwen 分析、规划与复核")
    agent.add_argument("--explore", action="store_true", help="允许对目标项目执行少量样本操作")
    replay = commands.add_parser("run", help="在指定地址执行一份计划文件")
    _target_arguments(replay)
    replay.add_argument("--plan", type=Path, required=True)
    archived = commands.add_parser("replay", help="按运行编号原样复验已归档的计划，内置看板可指定修复版")
    archived.add_argument("run_id", help="要复验的运行编号")
    archived.add_argument("--variant", choices=("broken", "fixed", "counter", "normal"), help="内置看板的版本，默认沿用原运行")
    _output_arguments(archived)
    review = commands.add_parser("review", help="离线审查计划文件，不启动浏览器")
    review.add_argument("file", type=Path)
    revision = commands.add_parser("revise", help="按原始摘要和建议编号另存计划，等待执行")
    revision.add_argument("run_id")
    revision.add_argument("--sha256", required=True)
    revision.add_argument("--accept", nargs="+", required=True)
    revision.add_argument("--runs-dir", type=Path, default=Path("runs"))
    commands.add_parser("doctor", help="检查浏览器与模型配置")
    commands.add_parser("configure", help="配置兼容 Chat Completions 的模型服务")
    verify = commands.add_parser("verify", help="校验运行目录的 SHA-256 清单")
    verify.add_argument("directory", type=Path)
    return parser


async def _doctor(root: Path) -> int:
    try:
        print("浏览器：" + await browser_status() + "，可以启动")
    except Exception as exc:
        print("浏览器：" + friendly_error(exc), file=sys.stderr)
        return 2
    try:
        model = load_settings(root)
        print("模型配置：" + ("已读取，未向服务发送请求" if model else "未配置，可运行内置看板示例"))
    except WorkbenchError as exc:
        print("模型配置：" + str(exc), file=sys.stderr)
        return 2
    return 0


def _configure(root: Path) -> int:
    model = input("模型 ID：").strip()
    base_url = input("模型地址（例如 https://api.deepseek.com/v1）：").strip()
    key = getpass.getpass("API Key（可留空以连接无鉴权的本机模型）：").strip()
    settings = ModelSettings(model=model, base_url=base_url, api_key=key)
    settings.endpoint
    path = Path(os.environ.get("JIUWEN_MODEL_CONFIG", root / ".model.json"))
    write_json(path, settings.model_dump())
    print(f"已保存模型配置至 {path.resolve()}")
    return 0


def _verify(root: Path) -> int:
    directory = root.resolve()
    manifest = directory / "manifest.sha256"
    entries = manifest.read_text(encoding="utf-8").splitlines()
    names = set()
    for line in entries:
        checksum, delimiter, name = line.partition("  ")
        path = (directory / name).resolve()
        if not delimiter or not path.is_relative_to(directory) or not path.is_file() or digest(path) != checksum:
            raise WorkbenchError(f"证据校验失败：{name or '清单格式错误'}")
        names.add(name)
    actual = {p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file() and p != manifest}
    if not entries or names != actual or len(entries) != len(names):
        raise WorkbenchError("运行目录的文件与清单不一致")
    print(f"{len(entries)} 个证据文件的 SHA-256 校验通过")
    return 0


async def _execute(args: argparse.Namespace, target: Target, root: Path, plan: Plan | None = None) -> int:
    preview = getattr(args, "plan_only", False)
    model = None
    if plan is None:
        requirements = parse_requirements(args.requirements.read_text(encoding="utf-8-sig"))
        model = load_settings(root)
        if model is None:
            raise WorkbenchError("请运行 uv run --locked python -m acceptance_agent configure 配置模型")
    else:
        requirements = [case.requirement for case in plan.cases]
    mode = {"agent": "plan" if preview else "audit", "demo": "demo", "run": "replay"}[args.command]
    run = Run(args.runs_dir.resolve(), target, requirements, mode, variant=getattr(args, "variant", None))
    await run_acceptance(
        run, target, requirements, plan=plan, model=model, preview=preview,
        workflow=getattr(args, "workflow", False), explore=getattr(args, "explore", False), headed=args.headed,
    )
    return _report(run)


async def _replay(args: argparse.Namespace) -> int:
    return _report(await replay_run(args.runs_dir.resolve(), args.run_id, args.variant, headed=args.headed))


def _report(run: Run) -> int:
    result = run.data
    print(json.dumps({
        "id": result["id"], "state": result["state"], "verdict": result["verdict"], "summary": result["summary"],
        "model_calls": len(result["model_calls"]), "plan_sha256": result["plan_sha256"],
        "source_id": result["source_id"], "message": result["message"], "directory": str(run.path),
        "report": str(run.path / "report.html"),
    }, ensure_ascii=False, indent=2))
    if result["verdict"] == "passed" or result["state"] == "planned":
        return 0
    return 1 if result["verdict"] == "failed" else 2


def _serve(args: argparse.Namespace, root: Path) -> int:
    from .web import create_app

    if not 1 <= args.port <= 65535 or not 0 <= args.demo_port <= 65535:
        raise WorkbenchError("工作台端口和看板端口超出范围")
    app = create_app(root, args.port, args.demo_port)
    opener = None
    if args.open:
        opener = Timer(1.0, webbrowser.open, args=(f"http://127.0.0.1:{args.port}/",))
        opener.daemon = True
        opener.start()
    try:
        uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)
    finally:
        if opener:
            opener.cancel()
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    args = _arguments().parse_args()
    root = Path.cwd()
    try:
        if args.command == "serve":
            return _serve(args, root)
        if args.command == "review":
            from .review import inspect_plan
            print(json.dumps(inspect_plan(Plan.model_validate_json(args.file.read_bytes())), indent=2, ensure_ascii=False))
            return 0
        if args.command == "revise":
            from .review import propose
            return _report(propose(args.runs_dir.resolve(), args.run_id, args.sha256, args.accept))
        if args.command == "doctor":
            return asyncio.run(_doctor(root))
        if args.command == "configure":
            return _configure(root)
        if args.command == "verify":
            return _verify(args.directory)
        if args.command == "serve-demo":
            with serve_demo(args.port) as url:
                print(f"交付版 {url}/broken\n修复版 {url}/fixed", flush=True)
                Event().wait()
            return 0
        if args.command == "replay":
            return asyncio.run(_replay(args))
        if args.command == "demo":
            with serve_demo() as url:
                target = Target(base_url=url, start_path="/" + args.variant)
                return asyncio.run(_execute(args, target, root, demo_plan()))
        target = Target(base_url=args.base_url, start_path=args.start_path)
        plan = Plan.model_validate_json(args.plan.read_bytes()) if args.command == "run" else None
        return asyncio.run(_execute(args, target, root, plan))
    except KeyboardInterrupt:
        return 130
    except (WorkbenchError, ValidationError, OSError) as exc:
        print(friendly_error(exc), file=sys.stderr)
        return 2
