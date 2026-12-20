"""Exercise sequential workbench sessions against a single server for at least 30 minutes."""

from __future__ import annotations

import argparse
import hashlib
import json
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from acceptance_agent.evidence import FINAL_STATES  # noqa: E402
from acceptance_agent.web import create_app  # noqa: E402


def execute(client: httpx.Client, root: Path, endpoint: str, body: dict) -> dict:
    record = client.post(endpoint, json=body).raise_for_status().json()
    path = "/api/runs/" + record["id"]
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        record = client.get(path).raise_for_status().json()
        if record["state"] in FINAL_STATES:
            break
        time.sleep(0.6)
    if record["state"] != "completed":
        raise RuntimeError(f"Unexpected state: {record['state']}")
    client.get(path + "/files/report.html").raise_for_status()
    directory = root / "runs" / record["id"]
    for line in (directory / "manifest.sha256").read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        target = (directory / name).resolve()
        if not target.is_relative_to(directory) or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"Invalid evidence: {name}")
    return record


def check(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=False)

    def log(event: str, **data) -> None:
        row = {"event": event, **data, "time": datetime.now().astimezone().isoformat(timespec="seconds")}
        with (output / "events.jsonl").open("a", encoding="utf-8") as handle:
            print(json.dumps(row, ensure_ascii=False), file=handle)
        if event != "probe":
            print(row, flush=True)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(uvicorn.Config(create_app(output, port, 0), host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while not server.started:
            if not thread.is_alive():
                raise RuntimeError("Server failed to start")
            time.sleep(0.1)
        start = time.monotonic()
        log("start")
        for minute in range(0, 31, 5):
            with httpx.Client(base_url=url, trust_env=False, timeout=20) as client:
                while time.monotonic() < start + minute * 60:
                    time.sleep(max(0, min(15, start + minute * 60 - time.monotonic())))
                    client.get("/").raise_for_status()
                    log("probe", elapsed=round(time.monotonic() - start, 2))
                client.get("/").raise_for_status()
                token = client.get("/api/config").raise_for_status().json()["token"]
                client.headers.update({"Origin": url, "X-Acceptance-Token": token})
                a = execute(client, output, "/api/runs", {"mode": "demo", "variant": "broken"})
                b = execute(client, output, f"/api/runs/{a['id']}/replay", {"variant": "fixed"})
                failed = [case["id"] for case in a["cases"] if case["status"] == "failed"]
                passed = [a["summary"]["passed"], b["summary"]["passed"]]
                if failed != ["R4"] or passed != [4, 5] or b["source_id"] != a["id"] or b["plan_sha256"] != a["plan_sha256"]:
                    raise RuntimeError(f"Unexpected pair: {a['id']}, {b['id']}")
                # The counter lab: the original plan misses the fault, the reviewed one catches it on the same page.
                c = execute(client, output, "/api/runs", {"mode": "counter"})
                d = client.post(f"/api/runs/{c['id']}/revise", json={
                    "sha256": c["plan_sha256"], "selected": ["R2.6.substring"],
                }).raise_for_status().json()
                e = execute(client, output, f"/api/runs/{d['id']}/replay", {})
                f = execute(client, output, f"/api/runs/{e['id']}/replay", {"variant": "normal"})
                lab = [c["summary"]["passed"], e["summary"]["passed"], f["summary"]["passed"]]
                caught = [case["id"] for case in e["cases"] if case["status"] == "failed"]
                if lab != [5, 4, 5] or caught != ["R2"] or not d["plan_sha256"] == e["plan_sha256"] == f["plan_sha256"]:
                    raise RuntimeError(f"Unexpected counter lab: {c['id']}, {e['id']}, {f['id']}")
                log("cycle", elapsed=round(time.monotonic() - start, 2), broken=a["id"], fixed=b["id"],
                    sha256=b["plan_sha256"], passed=passed, failed=failed,
                    counter=c["id"], revised=d["id"], caught=e["id"], normal=f["id"], lab=lab)
        log("end", elapsed=round(time.monotonic() - start, 2))
    finally:
        server.should_exit = True
        thread.join(10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("runs") / datetime.now().strftime("stability-%Y%m%d-%H%M%S"))
    check(parser.parse_args().output.resolve())
