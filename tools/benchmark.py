"""Run every requirement against clean and independently mutated local pages."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager
import json
import mimetypes
from http.server import BaseHTTPRequestHandler
from zipfile import ZipFile
from pathlib import Path
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from acceptance_agent.demo import ASSETS, SAMPLES, LocalServer, counter_plan
from acceptance_agent.evidence import Run, write_json
from acceptance_agent.review import inspect_plan, strengthen
from acceptance_agent.runner import run_acceptance
from acceptance_agent.schema import Target
from tools.benchmark_cases import SUITES, FAULTS
from tools.package_submission import verify_run

FILES = {"alpha.txt": "orchid budget", "beta.txt": "azure budget", "beta24.txt": "river delta"}
FOLDERS = {"board": ASSETS, "todo": SAMPLES / "todomvc", "search": SAMPLES / "search", "shop": SAMPLES / "shop"}


@contextmanager
def engine(source):
    if not source:
        def local(q, mode):
            return sorted(name for name, text in FILES.items()
                          if q.casefold() in (name if mode == "filename" else name + " " + text).casefold())
        yield "本地示例检索", local
        return
    source = source.resolve()
    python = source / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    args = [str(python), "-X", "utf8", str(ROOT / "tools/seekfolio_adapter.py"), str(source)]
    lock = threading.Lock()
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8") as p:
        def exchange(obj):
            with lock:
                print(json.dumps(obj), file=p.stdin, flush=True)
                return p.stdout.readline().strip()
        try:
            if exchange(FILES) != "READY":
                raise RuntimeError("SeekFolio 初始化失败，未使用替代检索")
            yield "SeekFolio", lambda q, mode: json.loads(exchange([q, mode]))
        finally:
            p.stdin.close()
            p.wait(timeout=15)


def assets(app, fault):
    data = {"/" + p.name: p.read_bytes() for p in FOLDERS[app].iterdir() if p.suffix in {".html", ".css", ".js"}}
    if fault:
        _, name, old, new = fault
        key = "/" + name
        if data[key].count(old.encode()) != 1:
            raise ValueError(f"注错位置缺失或不唯一 {app} {old}")
        data[key] = data[key].replace(old.encode(), new.encode())
    return data


@contextmanager
def serve(app, fault, engine_name, query):
    data = assets(app, fault)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                return self.send_error(400)
            path = "/index.html" if url.path in {"/fixed", "/"} else url.path
            if path == "/search" and app == "search":
                args = parse_qs(url.query)
                q = args.get("q", [""])[0]
                mode = args.get("mode", [""])[0]
                if mode not in {"filename", "keyword"} or len(q) > 120:
                    return self.send_error(400)
                body = json.dumps({"files": query(q, mode), "engine": engine_name}).encode()
                mime = "application/json"
            elif path in data:
                body = data[path]
                mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    with LocalServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        try:
            yield Target(base_url=f"http://127.0.0.1:{server.server_port}",
                         start_path="/fixed" if app == "board" else "/index.html")
        finally:
            server.shutdown()
            thread.join()


async def evaluate(output, target, plan):
    requirements = [case.requirement for case in plan.cases]
    record = Run(output / "runs", target, requirements, "replay")
    data = await run_acceptance(record, target, requirements, plan=plan)
    verify_run(record.path)
    if data["state"] != "completed" or data["summary"]["error"] or data["summary"]["not_run"]:
        raise RuntimeError(f"执行异常，不能计为检出 {record.path} {data['message']}")
    # A dropped JS resource or an uncaught page exception can look like a
    # business failure. Reject the pair before counting it as a detection.
    for case in data["cases"]:
        with ZipFile(record.path / case["trace"]) as trace:
            for line in trace.read("trace.network").splitlines():
                entry = json.loads(line)["snapshot"]
                if (urlsplit(entry["request"]["url"]).path.endswith((".js", ".css"))
                        and entry["response"]["status"] != 200):
                    raise RuntimeError(f"页面资源不完整 {record.path} {case['id']}")
            if any(json.loads(line).get("method") == "pageError" for line in trace.read("trace.trace").splitlines()):
                raise RuntimeError(f"页面脚本异常 {record.path} {case['id']}")
    return {"run": data["id"], "sha256": data["plan_sha256"], "seconds": data["elapsed_seconds"],
            "calls": len(data["model_calls"]), "passed": data["summary"]["passed"],
            "failed": [case["id"] for case in data["cases"] if case["status"] == "failed"]}


def summarize(rows):
    clean = [r for r in rows if not r["fault"]]
    mutated = [r for r in rows if r["fault"]]
    stats = {}
    for arm in ("original", "reviewed"):
        stats[arm] = {"caught": sum(bool(r[arm]["failed"]) for r in mutated),
                      "false_positives": sum(len(r[arm]["failed"]) for r in clean),
                      "seconds": round(sum(r[arm]["seconds"] for r in rows), 2),
                      "calls": sum(r[arm]["calls"] for r in rows)}
    return {"applications": len(clean), "requirements": sum(r["size"] for r in clean),
            "faults": len(mutated), **stats}


async def main(args):
    start = time.monotonic()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    with engine(args.seekfolio) as (name, query):
        for app in args.apps:
            plan = counter_plan() if args.original_todo else SUITES[app]()
            selected = inspect_plan(plan)["suggested"]
            repaired = strengthen(plan, selected) if selected else plan
            faults = [None] if args.clean else [None, *FAULTS[app]]
            for idx, fault in enumerate(faults):
                row = dict(app=app, size=len(plan.cases), fault=fault[0] if fault else None, edits=selected)
                with serve(app, fault, name, query) as target:
                    arms = [("original", plan), ("reviewed", repaired)]
                    for arm, current in (arms if idx % 2 == 0 else reversed(arms)):
                        row[arm] = await evaluate(output, target, current)
                print(app, row["fault"], row["original"]["failed"], row["reviewed"]["failed"], flush=True)
                rows.append(row)
                write_json(output / "results.json", {"engine": name, "elapsed": round(time.monotonic()-start, 2),
                                                      "summary": summarize(rows), "rows": rows})
                if not fault and (row["original"]["failed"] or row["reviewed"]["failed"]):
                    raise RuntimeError("正常页存在误报，先核对用例，避免把误报计作检出")
    print(summarize(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seekfolio", type=Path)
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--apps", nargs="+", choices=SUITES, default=list(SUITES))
    parser.add_argument("--original-todo", action="store_true", help="仅测试原始模型生成的五条 TodoMVC 需求")
    args = parser.parse_args()
    if args.original_todo:
        args.apps = ["todo"]
    asyncio.run(main(args))
