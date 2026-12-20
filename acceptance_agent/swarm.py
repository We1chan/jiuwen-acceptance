"""Structured local acceptance tools for the JiuwenSwarm MCP client."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

from .demo import demo_plan, serve_demo
from .evidence import Run
from .planning import load_settings
from .coach import draft, probes, recall, remember
from .review import inspect_plan, propose
from .runner import friendly_error, load_archived_plan, replay_run, run_acceptance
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
        "plan": (load_archived_plan(run.path.parent, result["id"])[1].model_dump(exclude_none=True)
                 if result["state"] == "planned" else None),
        "diagnosis": result.get("diagnosis", []), "supplement": result.get("supplement"),
        "review": result.get("review"), "workflow": result.get("workflow"),
        "report": str(run.path / "report.html") if (run.path / "report.html").is_file() else None,
        "result": str(run.path / "result.json"),
    }


def _target(base_url: str, start_path: str) -> Target:
    try:
        return Target(base_url=base_url, start_path=start_path)
    except ValidationError as exc:
        # The MCP client shows the message as is, so never pass on pydantic's English wrapper.
        raise WorkbenchError(friendly_error(exc)) from None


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
    async def acceptance_preview(base_url: str, requirements: list[str], start_path: str = "/",
                                 workflow: bool = False, explore: bool = False) -> dict[str, Any]:
        """观察用户指定的本机测试项目，生成待审阅的计划。每项是一条中文功能需求。"""
        target = _target(base_url, start_path)
        items = parse_requirements("\n".join(requirements))
        model = load_settings(root)
        if model is None:
            raise WorkbenchError("请先为 Jiuwen Acceptance 配置规划模型，内置看板仍可直接运行")
        run = Run(runs, target, items, "plan")
        await run_acceptance(run, target, items, model=model, preview=True, workflow=workflow, explore=explore)
        return _summary(run)

    @server.tool(structured_output=True)
    async def acceptance_replay(run_id: str, variant: Literal["broken", "fixed", "normal", "counter"] | None = None) -> dict[str, Any]:
        """执行已审阅的计划或复验已有任务。内置看板可以指定 fixed，复用原计划核对修复结果。"""
        return _summary(await replay_run(runs, run_id, variant))

    @server.tool(structured_output=True)
    async def acceptance_review(run_id: str) -> dict[str, Any]:
        """只读审查归档计划，返回需求矩阵、反例、可采纳项和原始摘要。"""
        source, plan = load_archived_plan(runs, run_id)
        return {"sha256": source["plan_sha256"], **inspect_plan(plan),
                "probes": {k: v[0] for k, v in probes(plan).items()},
                "diagnosis": source.get("diagnosis", []), "recalled": recall(runs, source, plan)}

    @server.tool(structured_output=True)
    async def acceptance_supplement(run_id: str, sha256: str, key: str) -> dict[str, Any]:
        """根据审查中选定的 probes 键创建独立补测草案，不执行。经用户审阅确认后才允许复验。"""
        return _summary(draft(runs, run_id, sha256, key))

    @server.tool(structured_output=True)
    async def acceptance_remember(run_id: str, sha256: str, key: str, forget: bool = False) -> dict[str, Any]:
        """用户明确核实漏检后记录该项目字段指纹。forget 为 true 时移除。不会改变计划。"""
        return remember(runs, run_id, sha256, key, forget)

    @server.tool(structured_output=True)
    async def acceptance_revise(run_id: str, sha256: str, selected: list[str]) -> dict[str, Any]:
        """用户确认后以选择的建议生成独立计划，等待用户同意再执行。"""
        return _summary(propose(runs, run_id, sha256, selected))

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Jiuwen Acceptance MCP server")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    create_server(args.project_root.resolve()).run(transport="stdio")


if __name__ == "__main__":
    main()
