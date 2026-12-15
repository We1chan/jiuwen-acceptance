from __future__ import annotations

import asyncio
import json
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import SpooledTemporaryFile
from typing import Literal
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from . import __version__
from .demo import REQUIREMENTS, counter_plan, demo_plan, serve_demo
from .evidence import FINAL_STATES, RUN_ID, Run, digest
from .planning import load_settings
from .workflow import PYTHON
from .review import propose
from .coach import draft, remember
from .runner import friendly_error, run_acceptance
from .schema import Plan, StrictModel, Target, WorkbenchError, error_text, parse_requirements

WEB_FILES = Path(__file__).with_name("static")
ARTIFACT = re.compile(
    r"(?:(?:plan|result|model|observation|review)\.json|issues\.md|report\.html|manifest\.sha256|"
    r"evidence/R(?:[1-9]|1[0-2])/(?:trace\.zip|start\.png|step-\d{2}\.png))"
)


class StartRequest(StrictModel):
    target: Target | None = None
    requirements: str = Field(default="", max_length=8000)
    mode: Literal["demo", "plan", "audit", "counter"] = "plan"
    variant: Literal["broken", "fixed"] = "broken"
    explore: bool = False
    workflow: bool = False


class RevisionRequest(StrictModel):
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    selected: list[str] = Field(min_length=1, max_length=120)


class ProbeRequest(StrictModel):
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    key: str = Field(min_length=1, max_length=80)


class HistoryRequest(ProbeRequest):
    forget: bool = False


class ReplayRequest(StrictModel):
    target: Target | None = None
    variant: Literal["broken", "fixed", "counter", "normal"] | None = None


def _bundle(path: Path):
    file = SpooledTemporaryFile(max_size=4 * 1024 * 1024)
    try:
        with ZipFile(file, "w", compression=ZIP_DEFLATED) as archive:
            for item in sorted(path.rglob("*")):
                relative = item.relative_to(path).as_posix()
                if ARTIFACT.fullmatch(relative) and item.is_file() and item.resolve().is_relative_to(path):
                    archive.write(item, relative)
        file.seek(0)
        return file
    except BaseException:
        file.close()
        raise


def _chunks(file):
    with file:
        while data := file.read(128 * 1024):
            yield data


class Workbench:
    def __init__(self, root: Path, port: int, demo_port: int):
        self.root = root
        self.results = (self.root / "runs").resolve()
        self.results.mkdir(parents=True, exist_ok=True)
        self.port = port
        self.demo_port = demo_port
        self.demo_url = ""
        self.active: tuple[Run, asyncio.Task] | None = None

    def demo_target(self, variant: str) -> Target:
        path = "/" + variant + ("/index.html" if variant in {"counter", "normal"} else "")
        return Target(base_url=self.demo_url, start_path=path)

    def check_target(self, target: Target | None) -> Target:
        if target is None:
            raise HTTPException(422, "请填写待验收项目地址")
        if (urlsplit(target.base_url).port or 80) == self.port:
            raise HTTPException(422, "待验收项目需使用与工作台不同的端口")
        return target

    def run_path(self, run_id: str) -> Path:
        path = self.results / run_id
        if not RUN_ID.fullmatch(run_id) or not path.is_dir() or not path.resolve().is_relative_to(self.results):
            raise HTTPException(404, "找不到该运行记录")
        return path

    def lookup(self, run_id: str) -> dict:
        try:
            return json.loads((self.run_path(run_id) / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise HTTPException(404, "无法读取运行记录") from None

    def enqueue(self, target: Target, requirements: list, mode: str, *, plan: Plan | None = None,
                source_id: str | None = None, variant: str | None = None, model=None,
                explore: bool = False, workflow: bool = False) -> dict:
        if self.active and not self.active[1].done():
            raise HTTPException(409, "已有验收任务在运行，请等待完成或先取消")
        run = Run(self.results, target, requirements, mode, source_id=source_id, variant=variant)
        task = asyncio.create_task(run_acceptance(
            run, target, requirements, plan=plan, model=model, preview=mode == "plan", explore=explore, workflow=workflow,
        ))
        self.active = run, task
        return run.data

    async def stop(self, run_id: str | None = None) -> bool:
        if self.active:
            run, task = self.active
            if not task.done() and (run_id is None or run.data["id"] == run_id):
                was_queued = run.data["state"] == "queued"
                task.cancel()
                if was_queued:
                    run.finish("cancelled", "任务在执行前已取消")
                return True
        return False


def create_app(root: Path, port: int = 8767, demo_port: int = 8768) -> FastAPI:
    workbench = Workbench(root.resolve(), port, demo_port)
    token = secrets.token_urlsafe(32)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if port == 80:
        hosts.update({"127.0.0.1", "localhost"})

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            demo = serve_demo(workbench.demo_port)
            demo_url = demo.__enter__()
        except OSError:
            demo = serve_demo()
            demo_url = demo.__enter__()
        workbench.demo_url = demo_url
        try:
            yield
        finally:
            await workbench.stop()
            if workbench.active:
                await asyncio.gather(workbench.active[1], return_exceptions=True)
            demo.__exit__(None, None, None)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None, title="Jiuwen Acceptance")
    app.mount("/static", StaticFiles(directory=WEB_FILES), name="static")

    @app.middleware("http")
    async def check_origin(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in hosts:
            return JSONResponse({"detail": "请通过本机工作台地址访问"}, 400)
        if request.method == "POST":
            origin = request.headers.get("origin")
            supplied = request.headers.get("x-acceptance-token", "")
            if (origin is not None and origin != "http://" + host) or not secrets.compare_digest(supplied, token):
                return JSONResponse({"detail": "请求来源无效，请刷新工作台"}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError):
        return JSONResponse({"detail": error_text(exc.errors()[0])}, 422)

    @app.get("/")
    async def index():
        return FileResponse(WEB_FILES / "index.html")

    @app.get("/api/config")
    async def config():
        try:
            configured = load_settings(workbench.root) is not None
            model_error = ""
        except WorkbenchError as exc:
            configured, model_error = False, str(exc)
        return {
            "workflow_available": PYTHON.is_file(), "token": token, "version": __version__, "demo_url": workbench.demo_url, "model_ready": configured,
            "model_error": model_error, "demo_requirements": REQUIREMENTS,
        }

    @app.get("/api/runs")
    async def history():
        records = []
        for item in sorted(workbench.results.iterdir(), reverse=True):
            if not RUN_ID.fullmatch(item.name):
                continue
            try:
                record = workbench.lookup(item.name)
            except HTTPException:
                continue
            records.append({
                field: record.get(field)
                for field in ("id", "mode", "state", "verdict", "variant", "summary", "queued_at", "source_id")
            })
            if len(records) == 20:
                break
        return records

    @app.post("/api/runs", status_code=202)
    async def start(body: StartRequest):
        if body.mode == "counter":
            plan = counter_plan()
            return workbench.enqueue(workbench.demo_target("counter"), [c.requirement for c in plan.cases],
                                     "demo", plan=plan, variant="counter")
        if body.mode == "demo":
            plan = demo_plan()
            return workbench.enqueue(
                workbench.demo_target(body.variant), [case.requirement for case in plan.cases],
                "demo", plan=plan, variant=body.variant,
            )
        target = workbench.check_target(body.target)
        try:
            requirements = parse_requirements(body.requirements)
            model = load_settings(workbench.root)
            if model is None:
                raise WorkbenchError("请先运行 setup-model.cmd 配置模型服务")
        except WorkbenchError as exc:
            raise HTTPException(422, str(exc)) from None
        return workbench.enqueue(target, requirements, body.mode, model=model, explore=body.explore, workflow=body.workflow)

    @app.get("/api/runs/{run_id}")
    async def status(run_id: str):
        record = workbench.lookup(run_id)
        active = workbench.active
        if record["state"] in {"running", "queued"} and (not active or active[0].data["id"] != run_id):
            return {**record, "state": "error", "verdict": "error", "message": "上一次进程已停止，本轮未完整执行"}
        return record

    @app.post("/api/runs/{run_id}/cancel", status_code=202)
    async def cancel(run_id: str):
        if not await workbench.stop(run_id):
            raise HTTPException(409, "该任务已结束或没有在运行")
        return {"id": run_id}

    @app.post("/api/runs/{run_id}/supplement", status_code=201)
    async def supplement(run_id: str, body: ProbeRequest):
        try:
            return draft(workbench.results, run_id, body.sha256, body.key).data
        except WorkbenchError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post("/api/runs/{run_id}/remember")
    async def memory(run_id: str, body: HistoryRequest):
        try:
            return remember(workbench.results, run_id, body.sha256, body.key, body.forget)
        except (WorkbenchError, OSError) as exc:
            raise HTTPException(409, friendly_error(exc)) from None

    @app.post("/api/runs/{run_id}/revise", status_code=201)
    async def revise(run_id: str, body: RevisionRequest):
        try:
            return propose(workbench.results, run_id, body.sha256, body.selected).data
        except WorkbenchError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post("/api/runs/{run_id}/replay", status_code=202)
    async def replay(run_id: str, body: ReplayRequest):
        record = workbench.lookup(run_id)
        if record["state"] not in FINAL_STATES or not record["plan_sha256"]:
            raise HTTPException(409, "该任务没有已归档的可复验计划")
        location = workbench.run_path(run_id) / "plan.json"
        try:
            if digest(location) != record["plan_sha256"]:
                raise HTTPException(409, "计划文件已修改，无法执行原样复验")
            plan = Plan.model_validate_json(location.read_bytes())
        except (ValueError, OSError) as exc:
            raise HTTPException(422, friendly_error(exc)) from None
        if body.variant and not record["variant"]:
            raise HTTPException(422, "只有任务看板示例可切换版本")
        if body.target:
            target = workbench.check_target(body.target)
            variant = None
        elif record["variant"]:
            variant = body.variant or record["variant"]
            if (variant in {"broken", "fixed"}) != (record["variant"] in {"broken", "fixed"}):
                raise HTTPException(422, "请在同一个应用内切换版本")
            target = workbench.demo_target(variant)
        else:
            target = workbench.check_target(Target.model_validate(record["target"]))
            variant = None
        return workbench.enqueue(
            target, [case.requirement for case in plan.cases], "replay", plan=plan, source_id=run_id, variant=variant,
        )

    @app.get("/api/runs/{run_id}/bundle")
    async def download(run_id: str):
        path = workbench.run_path(run_id)
        if not (path / "manifest.sha256").is_file():
            raise HTTPException(409, "证据归档完成后可下载")
        package = await asyncio.to_thread(_bundle, path.resolve())
        return StreamingResponse(
            _chunks(package), media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="Jiuwen-Acceptance-{run_id}.zip"'},
        )

    @app.get("/api/runs/{run_id}/files/{name:path}")
    async def artifact(run_id: str, name: str):
        root_path = workbench.run_path(run_id).resolve()
        file = (root_path / name).resolve()
        if not ARTIFACT.fullmatch(name) or not file.is_relative_to(root_path) or not file.is_file():
            raise HTTPException(404, "证据文件不存在")
        return FileResponse(file)

    return app
