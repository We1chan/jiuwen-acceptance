"""Structured local acceptance tools for the JiuwenSwarm MCP client."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from .demo import demo_plan, serve_demo
from .evidence import Run
from .planning import load_settings
from .runner import replay_run, run_acceptance
from .schema import Target, WorkbenchError, parse_requirements

DemoVersion = Literal["broken", "fixed"]


def _summary(run: Run) -> dict:
    result = run.data
    return {
        "id": result["id"], "state": result["state"], "verdict": result["verdict"], "summary": result["summary"],
        "model_calls": len(result["model_calls"]), "plan_sha256": result["plan_sha256"],
        "source_id": result["source_id"], "message": result["message"],
        "cases": [
            {"id": case["id"], "status": case["status"], "message": case["message"],
             "problem": next((
                 {"step": i, "action": step["label"], "expected": step["expected"], "actual": step["actual"],
                  "screenshot": str(run.path / step["screenshot"]) if step["screenshot"] else None}
                 for i, step in enumerate(case["steps"], 1) if step["status"] in {"failed", "error"}
             ), None)}
            for case in result["cases"]
        ],
        "report": str(run.path / "report.html") if (run.path / "report.html").is_file() else None,
        "result": str(run.path / "result.json"),
    }


def create_server(root: Path) -> FastMCP:
    runs = (root / "runs").resolve()
    server = FastMCP("Jiuwen Acceptance")

    @server.tool(structured_output=True)
    async def acceptance_demo(variant: DemoVersion = "broken") -> dict[str, Any]:
        """验收内置任务看板。broken 为交付版，fixed 为修复版。无需额外模型配置。"""
        plan = demo_plan()
        requirements = [case.requirement for case in plan.cases]
        with serve_demo() as origin:
            target = Target(base_url=origin, start_path=f"/{variant}")
            run = Run(runs, target, requirements, "demo", variant=variant)
            await run_acceptance(run, target, requirements, plan=plan)
        return _summary(run)

    @server.tool(structured_output=True)
    async def acceptance_preview(base_url: str, requirements: list[str], start_path: str = "/") -> dict[str, Any]:
        """观察用户指定的本机测试项目，生成待审阅的计划。每项是一条中文功能需求。"""
        target = Target(base_url=base_url, start_path=start_path)
        items = parse_requirements("\n".join(requirements))
        model = load_settings(root)
        if model is None:
            raise WorkbenchError("请先为 Jiuwen Acceptance 配置规划模型，内置看板仍可直接运行")
        run = Run(runs, target, items, "plan")
        await run_acceptance(run, target, items, model=model, preview=True)
        return _summary(run)

    @server.tool(structured_output=True)
    async def acceptance_replay(run_id: str, variant: DemoVersion | None = None) -> dict[str, Any]:
        """执行已审阅的计划或复验已有任务。内置看板可以指定 fixed，复用原计划核对修复结果。"""
        return _summary(await replay_run(runs, run_id, variant))

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Jiuwen Acceptance MCP server")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    create_server(args.project_root.resolve()).run(transport="stdio")


if __name__ == "__main__":
    main()
