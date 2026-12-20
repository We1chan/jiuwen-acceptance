"""Run from the project root using the WorkSwarm venv and a clean checkout of the version under test.

The cases, release lock and page stay fixed in docs/r4. The checkout's revision is recorded in the output.
"""
import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
from heldout_assets import LIBS, prepare

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/r4"
REV = "14edd7224c339a4b1c9aed1b17be987e071a4d80"
CASES = json.loads((DOC / "cases.json").read_bytes())
FUN = {
    "dayjs": "dayjs('2024-04-18').format(x)",
    "currency.js": "currency(Number(x), {fromCents:true}).distribute(3)[0].toString()",
    "marked": "marked.parseInline(x)",
}


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def page(lib):
    return ("""<!doctype html><meta charset=utf-8><title>转换工具</title>
    <style>body{font:21px system-ui;margin:9% 20%;color:#133259}input,button{padding:12px;font:inherit}
    button{background:#193aa3;color:white}p{padding:20px;background:#ecf4ff}</style>
    <h1>转换工具</h1><label>输入内容 <input id="source"></label>
    <button id="run">计算</button><h2>计算结果</h2><p id="result" data-testid="result" role="status">等待计算</p>
    <script src="/lib.js"></script><script>document.querySelector('#run').onclick=()=>{
    const x=document.querySelector('#source').value; document.querySelector('#result').textContent="""
    + FUN[lib] + ";};</script>").encode()


def serve(lib, js):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path not in ("/", "/lib.js"):
                return self.send_error(404)
            html = self.path == "/"
            data = page(lib) if html else js
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8" if html else "text/javascript")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def limit_requests(out):
    # Bound the transport only. Planner prompt, parser and validators stay frozen.
    original = httpx.AsyncClient.stream
    ledger = out / "budget.json"
    usage = {"requests": 0, "input_bytes": 0}
    def bounded(self, method, url, *args, **kwargs):
        body = json.loads(kwargs["content"])
        if (url not in ("https://api.deepseek.com/chat/completions", "https://api.deepseek.com/v1/chat/completions")
                or body["model"] != "deepseek-flash"):
            raise ValueError("Unexpected model")
        size = len(kwargs["content"])
        if usage["requests"] >= 24 or usage["input_bytes"] + size > 160000:
            raise ValueError("Experiment budget reached")
        usage["requests"] += 1
        usage["input_bytes"] += size
        save(ledger, usage)
        body["max_tokens"] = 1800
        kwargs["content"] = json.dumps(body, ensure_ascii=False).encode()
        return original(self, method, url, *args, **kwargs)
    httpx.AsyncClient.stream = bounded


async def main(args):
    frozen = args.baseline.resolve()
    def git(*cmd):
        return subprocess.check_output(["git","-C",str(frozen),*cmd]).decode().strip()
    revision = git("rev-parse","HEAD")
    if git("status","--porcelain"):
        raise SystemExit("Use a clean checkout, for example the R3 baseline at " + REV)
    sys.path.insert(0, str(frozen))
    from acceptance_agent.browser import open_browser, isolated_context, open_page, observe, check_page
    from acceptance_agent.planning import load_settings, generate_plan, Planner
    from acceptance_agent.review import inspect_plan, strengthen
    from acceptance_agent.workflow import coordinate
    from acceptance_agent.runner import run_acceptance
    from acceptance_agent.evidence import Run
    from acceptance_agent.schema import Target, parse_requirements, Plan
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    save(out / "baseline.json", {"revision": revision, "live": args.live})
    lock = json.loads((DOC / "npm-lock.json").read_bytes())
    if not args.assets:
        args.assets = out / "assets"
        if prepare(args.assets) != lock:
            raise SystemExit("Release lock mismatch")
    for name, meta in lock.items():
        if hashlib.sha256((args.assets / name).read_bytes()).hexdigest() != meta["sha256"]:
            raise ValueError("Library mismatch")
    if args.live:
        model = load_settings(ROOT)
        if not model or model.model != "deepseek-flash":
            raise SystemExit("DeepSeek Flash required")
        limit_requests(out)
    results = []
    for idx, item in enumerate(CASES):
        lib = item["lib"]
        versions = LIBS[lib][:2]
        samples = [item["bug"], item["control"]][::(-1 if idx % 2 else 1)]
        requirements = parse_requirements("\n".join(
            f"在输入内容中填写“{x}”，点击计算，计算结果字段显示“{y}”。" for x,y in samples))
        servers = [serve(lib, (args.assets / f"{lib}-{v}.js").read_bytes()) for v in versions]
        targets = [Target(base_url=f"http://127.0.0.1:{s.server_port}") for s in servers]
        try:
            record = dict(lib=lib, bug_index=idx%2, preflight=[], plans={})
            for j, target in enumerate(targets):
                async with open_browser(target) as browser:
                    ctx = await isolated_context(browser, target)
                    p = await open_page(ctx)
                    await check_page(p, target)
                    if j == 1:
                        snapshot = await observe(p)
                        save(out / f"observation-{idx}.json", snapshot)
                    values = []
                    for x,y in samples:
                        await p.fill("#source", x)
                        await p.click("#run")
                        values.append(await p.inner_text("#result"))
                    record["preflight"].append(values)
                    await ctx.close()
            results.append(record)
            save(out / "results.json", results)
            for j, values in enumerate(record["preflight"]):
                if [v == y for v,(_,y) in zip(values,samples)] != [j==1 or k!=idx%2 for k in range(2)]:
                    raise ValueError("Historical version split did not reproduce")
            print(lib,record["preflight"],flush=True)
            for mode in ["single","workflow"][::(-1 if idx%2 else 1)]:
                desc = dict(calls=[], runs={})
                record["plans"][mode] = desc
                path = f"{idx}-{mode}.json"
                if args.live:
                    planner = Planner(model, desc["calls"])
                    start = time.monotonic()
                    try:
                        if mode=="single":
                            plan = await generate_plan(planner, requirements, snapshot)
                        else:
                            plan, desc["workflow"] = await coordinate(planner, requirements, snapshot, None, lambda *_:None)
                    except Exception as exc:
                        desc["error"] = type(exc).__name__
                        print("planning failed",lib,mode,desc["error"],flush=True)
                        continue
                    finally:
                        desc["seconds"]=round(time.monotonic()-start,3)
                        save(out / "results.json",results)
                    save(out / path, plan.model_dump(exclude_none=True))
                elif args.replay:
                    plan = Plan.model_validate_json((args.replay / path).read_bytes())
                else:
                    continue
                if [c.requirement for c in plan.cases] != requirements:
                    raise ValueError("Changed requirement")
                edits=inspect_plan(plan)["suggested"]
                desc["edits"]=edits
                for label, trial in [("original",plan)]+([("reviewed",strengthen(plan,edits))] if edits else []):
                    rows = desc["runs"][label] = {}
                    for j in ([0,1] if (idx+(mode=="single"))%2 else [1,0]):
                        target=targets[j]
                        run=Run(out/"runs",target,requirements,"replay")
                        data=await run_acceptance(run,target,requirements,plan=trial)
                        rows[str(j)]=dict(id=data["id"],sha=data["plan_sha256"],
                            cases=[c["status"] for c in data["cases"]],state=data["state"])
                        save(out / "results.json",results)
                    print(lib, mode, label, rows["0"]["cases"], rows["1"]["cases"],flush=True)
        finally:
            for server in servers:
                server.shutdown()
                server.server_close()


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--live", action="store_true", help="Use DeepSeek Flash, incurs charges")
    group.add_argument("--replay",type=Path)
    asyncio.run(main(parser.parse_args()))
