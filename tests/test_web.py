from __future__ import annotations

import io
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import uvicorn
from fastapi.testclient import TestClient
from playwright.async_api import Error as BrowserError, async_playwright, expect
from pydantic import ValidationError

from acceptance_agent.browser import launch_chromium
from acceptance_agent.evidence import Run
from acceptance_agent.runner import friendly_error
from acceptance_agent.schema import Requirement, Target
from acceptance_agent.web import create_app

PORT = 8767
DONE = {"completed", "planned", "error", "cancelled", "timeout"}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class MessageTests(unittest.TestCase):
    def test_validation_errors_read_as_chinese_sentences(self):
        with self.assertRaises(ValidationError) as remote:
            Target(base_url="http://example.com")
        self.assertEqual(friendly_error(remote.exception), "项目地址必须使用本机 HTTP，例如 http://127.0.0.1:3000")
        with self.assertRaises(ValidationError) as long:
            Target(base_url="http://127.0.0.1:" + "1" * 300)
        self.assertEqual(friendly_error(long.exception), "base_url：不能超过 250 个字符")

    def test_report_escapes_requirement_text(self):
        with tempfile.TemporaryDirectory() as location:
            target = Target(base_url="http://127.0.0.1:3000")
            run = Run(Path(location), target, [Requirement(id="R1", text="<script>alert(1)</script>")], "plan")
            run.finish("error", "<b>失败</b>")
            report = (run.path / "report.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", report)
        self.assertNotIn("<b>失败</b>", report)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", report)


class EdgeFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_uses_system_edge_only_when_chromium_was_not_downloaded(self):
        calls = []

        async def launch(**options):
            calls.append(options.get("channel"))
            if "channel" not in options:
                raise BrowserError("BrowserType.launch: Executable doesn't exist at chrome.exe")
            return "edge"

        browser, name = await launch_chromium(SimpleNamespace(chromium=SimpleNamespace(launch=launch)), headless=True)
        self.assertEqual((browser, name, calls), ("edge", "Microsoft Edge", [None, "msedge"]))

        async def broken(**_options):
            raise BrowserError("Target page, context or browser has been closed")

        with self.assertRaises(BrowserError):
            await launch_chromium(SimpleNamespace(chromium=SimpleNamespace(launch=broken)))


class WorkbenchApiTests(unittest.TestCase):
    def setUp(self):
        self.location = tempfile.TemporaryDirectory()
        self.addCleanup(self.location.cleanup)
        self.client = TestClient(create_app(Path(self.location.name), PORT, 0), base_url=f"http://127.0.0.1:{PORT}")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.token = self.client.get("/api/config").json()["token"]

    def post(self, path, body):
        return self.client.post(path, json=body, headers={"X-Acceptance-Token": self.token})

    def wait(self, run_id):
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            record = self.client.get(f"/api/runs/{run_id}").json()
            if record["state"] in DONE:
                return record
            time.sleep(0.2)
        self.fail("run did not finish")

    def test_counterexample_review_replay_and_clean_control(self):
        data = self.wait(self.post("/api/runs", {"mode": "counter"}).json()["id"])
        route = "/api/runs/" + data["id"]
        self.assertEqual(data["summary"]["passed"], 5)
        self.assertEqual(data["cases"][1]["steps"][5]["actual"], "10 items left")
        self.assertIn("weak", [r["code"] for r in data["diagnosis"]])
        event = {"sha256": data["plan_sha256"], "key": "R2.6.substring"}
        self.assertEqual(self.post(route + "/remember", {**event, "key": "R1.4.substring"}).status_code, 409)
        self.assertTrue(self.post(route + "/remember", event).json()["remembered"])
        again = self.wait(self.post("/api/runs", {"mode": "counter"}).json()["id"])
        self.assertEqual(again["review"]["recalled"], ["R2.6.substring"])
        probe = {**event, "key": "R2.6.assert_text"}
        self.assertEqual(self.post(route + "/supplement", {**probe, "sha256": "0"*64}).status_code, 409)
        extra = self.post(route + "/supplement", probe).json()
        self.assertEqual((extra["state"], extra["summary"]["not_run"]), ("planned", 1))
        # The draft matches the same field in full right after, which settles the remembered risk.
        self.assertEqual((extra["review"]["findings"], extra["review"]["recalled"]), ([], []))
        extra_run = self.wait(self.post("/api/runs/" + extra["id"] + "/replay", {}).json()["id"])
        self.assertEqual(extra_run["summary"]["failed"], 1)
        self.assertIn("difference", [r["code"] for r in extra_run["diagnosis"]])
        self.assertFalse(self.post(route + "/remember", {**event,"forget": True}).json()["remembered"])
        clean = self.wait(self.post("/api/runs/" + extra_run["id"] + "/replay", {"variant":"normal"}).json()["id"])
        self.assertEqual(clean["summary"]["passed"], 1)
        self.assertEqual(clean["review"]["recalled"], [])
        self.assertEqual(clean["plan_sha256"], extra["plan_sha256"])
        self.assertEqual(self.post(route + "/replay", {"variant": "fixed"}).status_code, 422)
        self.assertEqual(self.post(route + "/revise", {
            "sha256": "0" * 64, "selected": ["R2.6.substring"],
        }).status_code, 409)
        draft = self.post(route + "/revise", {
            "sha256": data["plan_sha256"], "selected": ["R2.6.substring"],
        }).json()
        self.assertEqual(draft["state"], "planned")
        self.assertNotEqual(draft["plan_sha256"], data["plan_sha256"])
        first = self.wait(self.post("/api/runs/" + draft["id"] + "/replay", {}).json()["id"])
        self.assertEqual(first["summary"]["failed"], 1)
        self.assertEqual(first["cases"][1]["status"], "failed")
        prefix = "/api/runs/" + first["id"]
        for name in ["issues.md", "review.json", first["cases"][1]["steps"][0]["before"]]:
            self.assertEqual(self.client.get(prefix + "/files/" + name).status_code, 200)
        second = self.wait(self.post(prefix + "/replay", {"variant": "normal"}).json()["id"])
        self.assertEqual(second["summary"]["passed"], 5)
        self.assertEqual(second["plan_sha256"], first["plan_sha256"])
        self.assertEqual(second["model_calls"], [])

    def test_requests_need_the_local_host_token_and_origin(self):
        self.assertEqual(self.client.get("/", headers={"Host": "attacker.test"}).status_code, 400)
        self.assertEqual(self.client.post("/api/runs", json={"mode": "demo"}).status_code, 403)
        foreign = self.client.post("/api/runs", json={"mode": "demo"}, headers={
            "X-Acceptance-Token": self.token, "Origin": "http://attacker.test",
        })
        self.assertEqual(foreign.status_code, 403)

    def test_invalid_target_reports_the_validator_message(self):
        response = self.post("/api/runs", {
            "mode": "plan", "target": {"base_url": "http://example.com"}, "requirements": "添加任务",
        })
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"], "项目地址必须使用本机 HTTP，例如 http://127.0.0.1:3000")

    def test_demo_run_replays_on_the_fixed_board_and_refuses_an_edited_plan(self):
        started = self.post("/api/runs", {"mode": "demo", "variant": "broken"})
        self.assertEqual(started.status_code, 202)
        run_id = started.json()["id"]
        self.assertEqual(self.post("/api/runs", {"mode": "demo"}).status_code, 409)
        first = self.wait(run_id)
        self.assertEqual(first["summary"], {"passed": 4, "failed": 1, "error": 0, "not_run": 0})

        files = f"/api/runs/{run_id}/files/"
        self.assertIn("4</b> / 5 通过", self.client.get(files + "report.html").text)
        self.assertEqual(self.client.get(files + "notes.txt").status_code, 404)
        bundle = self.client.get(f"/api/runs/{run_id}/bundle")
        with ZipFile(io.BytesIO(bundle.content)) as archive:
            self.assertTrue({"report.html", "result.json", "plan.json", "manifest.sha256"} <= set(archive.namelist()))

        replay = self.post(f"/api/runs/{run_id}/replay", {"variant": "fixed"})
        self.assertEqual(replay.status_code, 202)
        fixed = self.wait(replay.json()["id"])
        self.assertEqual(fixed["summary"]["passed"], 5)
        self.assertEqual((fixed["source_id"], fixed["plan_sha256"]), (run_id, first["plan_sha256"]))

        plan = Path(self.location.name, "runs", fixed["id"], "plan.json")
        plan.write_text(plan.read_text(encoding="utf-8") + " ", encoding="utf-8")
        self.assertEqual(self.post(f"/api/runs/{fixed['id']}/replay", {}).status_code, 409)


class WorkbenchPageTests(unittest.IsolatedAsyncioTestCase):
    async def test_page_runs_the_demo_and_replays_it_on_the_fixed_board(self):
        with tempfile.TemporaryDirectory() as location:
            port = _free_port()
            server = uvicorn.Server(uvicorn.Config(
                create_app(Path(location), port, 0), host="127.0.0.1", port=port, log_level="warning",
            ))
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            try:
                while not server.started:
                    time.sleep(0.05)
                errors = []
                async with async_playwright() as playwright:
                    browser, _ = await launch_chromium(playwright)
                    page = await browser.new_page(locale="zh-CN")
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    await page.goto(f"http://127.0.0.1:{port}/")
                    await page.get_by_role("button", name="开始验收").click()
                    await expect(page.locator(".verdict-title")).to_have_text("未通过", timeout=60000)
                    await expect(page.locator(".case.tone-failed .case-id")).to_have_text("R4")
                    await page.get_by_role("button", name="在修复版复验").click()
                    await expect(page.locator(".verdict-title")).to_have_text("通过", timeout=60000)
                    await expect(page.locator(".compare")).to_contain_text("R4")
                    await expect(page.locator(".history-item")).to_have_count(2)
                    await browser.close()
                self.assertEqual(errors, [])
            finally:
                server.should_exit = True
                thread.join(10)


if __name__ == "__main__":
    unittest.main()
