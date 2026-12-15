from __future__ import annotations

import re
from contextlib import contextmanager
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from .schema import Case, Locator, Plan, Selector, Step, parse_requirements

REQUIREMENTS = """输入任务名称并点击添加任务后，该任务出现在列表中。
新增任务后，用户可以勾选它，将其标为已完成。
有一个已完成任务和一个未完成任务时，切换到已完成仅显示已完成任务，切回全部显示两个任务。
新增任务并标记完成后刷新页面，任务名称和勾选状态仍然保留。
提交空白内容不应创建任务，应显示请输入任务名称的错误提示。"""

ASSETS = Path(__file__).with_name("demo_assets")


def _test_id(value: str) -> Selector:
    return Selector(by="test_id", value=value)


def _target(value: str, *, row: str | None = None, contains: str | None = None) -> Locator:
    return Locator(
        selector=_test_id(value), within=_test_id("task-row") if row else None, within_text=row, has_text=contains,
    )


@lru_cache(maxsize=1)
def demo_plan() -> Plan:
    field = _target("task-input")
    add = _target("add-task")
    rows = _target("task-row")

    def create(name: str) -> list[Step]:
        return [Step(op="fill", locator=field, value=name), Step(op="click", locator=add)]

    def task(name: str) -> Locator:
        return _target("task-row", contains=name)

    def checkbox(name: str) -> Locator:
        return _target("task-done", row=name)

    checks = [
        [*create("验收资料"), Step(op="assert_visible", locator=task("验收资料"), value=True)],
        [*create("核对交付"), Step(op="check", locator=checkbox("核对交付")),
         Step(op="assert_checked", locator=checkbox("核对交付"), value=True)],
        [*create("已核对材料"), *create("待录制演示"),
         Step(op="check", locator=checkbox("已核对材料")),
         Step(op="click", locator=_target("filter-done")),
         Step(op="assert_count", locator=rows, value=1),
         Step(op="assert_visible", locator=task("已核对材料"), value=True),
         Step(op="assert_visible", locator=task("待录制演示"), value=False),
         Step(op="click", locator=_target("filter-all")),
         Step(op="assert_count", locator=rows, value=2),
         Step(op="assert_visible", locator=task("待录制演示"), value=True)],
        [*create("持久任务"), Step(op="check", locator=checkbox("持久任务")), Step(op="reload"),
         Step(op="assert_visible", locator=task("持久任务"), value=True),
         Step(op="assert_checked", locator=checkbox("持久任务"), value=True)],
        [Step(op="fill", locator=field, value="   "), Step(op="click", locator=add),
         Step(op="assert_count", locator=rows, value=0),
         Step(op="assert_text", locator=_target("task-error"), value="请输入任务名称")],
    ]
    return Plan(cases=[
        Case(requirement=req, steps=steps) for req, steps in zip(parse_requirements(REQUIREMENTS), checks, strict=True)
    ])


SAMPLES = Path(__file__).resolve().with_name("bundled")
if not SAMPLES.is_dir():
    SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def counter_plan():
    return Plan.model_validate_json((SAMPLES / "todomvc-plan.json").read_bytes())


def sample_asset(path: str):
    match = re.fullmatch(r"/(counter|normal)/([a-z-]+\.(?:html|css|js))", path)
    if not match:
        return None
    mode, name = match.groups()
    file = SAMPLES / "todomvc" / name
    if not file.is_file() or file.is_symlink():
        return None
    body = file.read_bytes()
    if mode == "counter" and name == "template.js":
        body = body.replace(b"${activeTodos}", b"${activeTodos === 0 ? 10 : activeTodos}", 1)
    mime = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}[file.suffix]
    return body, mime + "; charset=utf-8"


class LocalServer(ThreadingHTTPServer):
    # One navigation can request CSS, JS and images concurrently on Windows.
    request_queue_size = 64


class _DemoHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(400)
            return
        path = urlsplit(self.path).path
        sample = sample_asset(path)
        if sample:
            data, mime = sample
        elif path in {"/", "/broken", "/fixed"}:
            name, mime = "index.html", "text/html; charset=utf-8"
        elif path == "/board.js":
            name, mime = "board.js", "text/javascript; charset=utf-8"
        elif path == "/board.css":
            name, mime = "board.css", "text/css; charset=utf-8"
        else:
            self.send_error(404)
            return
        if not sample:
            data = (ASSETS / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args) -> None:
        return


@contextmanager
def serve_demo(port: int = 0):
    with LocalServer(("127.0.0.1", port), _DemoHandler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()
