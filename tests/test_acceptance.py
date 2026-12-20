from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from playwright.async_api import Error as BrowserError, expect
from pydantic import ValidationError

from acceptance_agent.browser import check_page, isolated_context, observe, open_browser, open_page
from acceptance_agent.demo import demo_plan, serve_demo
from acceptance_agent.evidence import Run, digest
from acceptance_agent.planning import DraftStep, ModelSettings, explore_page
from acceptance_agent.runner import run_acceptance
from acceptance_agent.schema import Case, Locator, Plan, Selector, Step, Target, WorkbenchError, parse_requirements


class SchemaTests(unittest.TestCase):
    def test_only_loopback_origin_and_relative_page_path(self):
        for value in ("https://127.0.0.1:3000", "http://example.org", "http://localhost@127.0.0.1", "http://127.0.0.1/path"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                Target(base_url=value)
        with self.assertRaises(ValidationError):
            Target(base_url="http://localhost:3000", start_path="//example.org")

    def test_counting_rows_must_target_rows_not_their_list(self):
        requirement = parse_requirements("空白输入不应新增任务")[0]
        container = Locator(selector=Selector(by="css", value="ul.todo-list"))
        with self.assertRaises(ValidationError) as caught:
            Case(requirement=requirement, steps=[Step(op="assert_count", locator=container, value=0)])
        self.assertIn("within", str(caught.exception))
        rows = Locator(selector=Selector(by="css", value="li"), within=container.selector)
        Case(requirement=requirement, steps=[Step(op="assert_count", locator=rows, value=0)])

    def test_a_drafted_row_scope_must_be_a_row_not_the_list(self):
        catalog = {"E1": Selector(by="css", value="ul.todo-list"), "E2": Selector(by="css", value="li"),
                   "E3": Selector(by="css", value="input.toggle")}
        whole = DraftStep(op="check", target="E3", within="E1", within_text="已完成任务")
        with self.assertRaises(WorkbenchError) as caught:
            whole.expand(catalog)
        self.assertIn("行元素", str(caught.exception))
        row = whole.model_copy(update={"within": "E2"}).expand(catalog)
        self.assertEqual(row.locator.within, catalog["E2"])
        # Without within_text the list is a plain scope, which stays allowed.
        DraftStep(op="assert_count", target="E2", within="E1", value=1).expand(catalog)

    def test_a_drafted_count_of_a_bare_tag_needs_its_list(self):
        catalog = {"E1": Selector(by="css", value="ul.todo-list"), "E2": Selector(by="css", value="li"),
                   "E3": Selector(by="css", value="li.completed")}
        with self.assertRaises(WorkbenchError) as caught:
            DraftStep(op="assert_count", target="E2", value=0).expand(catalog)
        self.assertIn("within", str(caught.exception))
        for allowed in (DraftStep(op="assert_count", target="E2", within="E1", value=0),
                        DraftStep(op="assert_count", target="E3", value=0),
                        DraftStep(op="assert_count", target="E2", has_text="保留任务", value=1),
                        DraftStep(op="assert_visible", target="E2", value=True)):
            with self.subTest(step=allowed):
                allowed.expand(catalog)

    def test_a_role_requires_a_grounded_name(self):
        for name in (None, "#input"):
            with self.subTest(name=name), self.assertRaises(ValidationError):
                Selector(by="role", value="textbox", name=name)


def _write_response(writer, body: bytes, status: str = "200 OK", headers: bytes = b""):
    writer.write(
        f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n".encode()
        + headers + b"\r\n" + body
    )


class BrowserTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_bug_and_replay_share_plan_and_save_evidence(self):
        with tempfile.TemporaryDirectory() as location, serve_demo() as origin:
            plan = demo_plan()
            reqs = [case.requirement for case in plan.cases]
            first_target = Target(base_url=origin, start_path="/broken")
            first = Run(Path(location), first_target, reqs, "demo")
            baseline = await run_acceptance(first, first_target, reqs, plan=plan)
            fixed_target = Target(base_url=origin, start_path="/fixed")
            second = Run(Path(location), fixed_target, reqs, "replay", source_id=first.data["id"])
            fixed = await run_acceptance(second, fixed_target, reqs, plan=plan)

            self.assertEqual(baseline["summary"], {"passed": 4, "failed": 1, "error": 0, "not_run": 0})
            self.assertEqual(fixed["summary"]["passed"], 5)
            self.assertEqual(baseline["plan_sha256"], fixed["plan_sha256"])
            self.assertEqual(fixed["model_calls"], [])
            failed = baseline["cases"][3]
            self.assertEqual(failed["steps"][4]["status"], "failed")
            self.assertIs(failed["steps"][4]["actual"], False)
            self.assertEqual(failed["steps"][5]["status"], "not_run")
            self.assertTrue((first.path / failed["steps"][4]["screenshot"]).is_file())
            with ZipFile(first.path / failed["trace"]) as trace:
                self.assertIsNone(trace.testzip())
            for line in (second.path / "manifest.sha256").read_text(encoding="utf-8").splitlines():
                checksum, name = line.split("  ", 1)
                self.assertEqual(digest(second.path / name), checksum)

    async def test_proxy_blocks_cross_origin_redirect_but_allows_same_origin_redirect(self):
        foreign_requests = []

        async def foreign(reader, writer):
            foreign_requests.append(await reader.readline())
            _write_response(writer, b"<p>different local test app</p>")
            await writer.drain()
            writer.close()

        foreign_server = await asyncio.start_server(foreign, "127.0.0.1", 0)
        foreign_port = foreign_server.sockets[0].getsockname()[1]

        async def fixture(reader, writer):
            first_line = await reader.readline()
            await reader.readuntil(b"\r\n\r\n")
            if b" /outside " in first_line:
                loc = f"Location: http://127.0.0.1:{foreign_port}/\r\n".encode()
                _write_response(writer, b"", "302 Found", loc)
            elif b" /inside " in first_line:
                _write_response(writer, b"", "302 Found", b"Location: /ok\r\n")
            else:
                _write_response(writer, b"<p>same local app</p>", headers=b"Content-Type: text/html\r\n")
            await writer.drain()
            writer.close()

        main_server = await asyncio.start_server(fixture, "127.0.0.1", 0)
        main_port = main_server.sockets[0].getsockname()[1]
        origin = f"http://127.0.0.1:{main_port}"
        inside = Target(base_url=origin, start_path="/inside")
        outside = Target(base_url=origin, start_path="/outside")
        async with main_server, foreign_server, open_browser(inside) as browser:
            context = await isolated_context(browser, inside)
            try:
                page = await open_page(context)
                self.assertEqual(await check_page(page, inside), 200)
                self.assertTrue(page.url.endswith("/ok"))
                with self.assertRaises((BrowserError, WorkbenchError)):
                    await check_page(page, outside)
                self.assertEqual(foreign_requests, [])
            finally:
                await context.close()

    async def test_streamed_model_draft_retries_then_previews_and_runs(self):
        requests = []

        async def model(reader, writer):
            headers = (await reader.readuntil(b"\r\n\r\n")).decode()
            length = next(int(line.split(":")[1]) for line in headers.splitlines() if line.lower().startswith("content-length:"))
            body = json.loads(await reader.readexactly(length))
            payload = json.loads(body["messages"][1]["content"])
            requests.append(payload)
            candidates = {
                item["locator"]["value"]: item["id"] for item in payload["page"]["catalog"]
                if item["locator"]["by"] == "test_id"
            }
            if "round" in payload:
                sequence = [
                    {"op": "click", "target": candidates["add-task"]},
                    {"op": "fill", "target": candidates["task-input"]},
                    {"op": "click", "target": candidates["add-task"]},
                ] if payload["round"] == 1 else []
                content = json.dumps({"steps": sequence})
            elif "previous_error" not in payload:
                content = "the first planning reply is malformed"
            else:
                plan = {"cases": [{"id": "R1", "steps": [
                    {"op": "fill", "target": candidates["task-input"], "value": "动态测试"},
                    {"op": "click", "target": candidates["add-task"]},
                    {"op": "check", "target": candidates["task-done"], "within": candidates["task-row"], "within_text": "动态测试"},
                    {"op": "assert_checked", "target": candidates["task-done"], "value": True},
                ]}]}
                content = json.dumps(plan, ensure_ascii=False)
            chunks = [
                {"choices": [{"delta": {"content": text}}]}
                for text in (content[:len(content) // 2], content[len(content) // 2:])
            ] + [{"choices": [], "usage": {"total_tokens": 18}}]
            stream = "".join("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n" for chunk in chunks)
            _write_response(writer, (stream + "data: [DONE]\n\n").encode(), headers=b"Content-Type: text/event-stream\r\n")
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(model, "127.0.0.1", 0)
        mock_port = server.sockets[0].getsockname()[1]
        settings = ModelSettings(model="fixture", base_url=f"http://127.0.0.1:{mock_port}/v1", api_key="not-a-real-key")
        async with server:
            with tempfile.TemporaryDirectory() as location, serve_demo() as origin:
                target = Target(base_url=origin, start_path="/fixed")
                reqs = parse_requirements("新增任务后可以勾选它并检查完成状态。")
                preview_run = Run(Path(location), target, reqs, "plan")
                preview = await run_acceptance(preview_run, target, reqs, model=settings, preview=True, explore=True)
                self.assertEqual(preview["state"], "planned", preview["message"])
                self.assertEqual(preview["summary"]["not_run"], 1)
                self.assertEqual(len(preview["model_calls"]), 4)
                self.assertEqual([item["round"] for item in requests[:2]], [1, 2])
                self.assertEqual(len(requests[1]["performed"]), 3)
                self.assertIn("previous_error", requests[3])
                self.assertNotIn("验收探索样本", requests[3]["start"]["aria"])
                self.assertIn("验收探索样本", requests[3]["page"]["aria"])
                self.assertIn("task-done", json.dumps(requests[3], ensure_ascii=False))
                self.assertNotIn("not-a-real-key", (preview_run.path / "model.json").read_text(encoding="utf-8"))
                plan = Plan.model_validate_json((preview_run.path / "plan.json").read_bytes())
                run = Run(Path(location), target, reqs, "replay")
                executed = await run_acceptance(run, target, reqs, plan=plan)
                self.assertEqual(executed["verdict"], "passed", executed["cases"])
                self.assertEqual(len(requests), 4)

    async def test_two_round_exploration_reveals_controls_that_need_data(self):
        page_html = """<!doctype html><meta charset="utf-8"><section>
<input class="new-todo" placeholder="What needs to be done?"><ul class="todo-list"></ul>
<footer class="footer" hidden><span class="todo-count"></span>
<button class="clear-completed" hidden>Clear completed</button></footer></section>
<script>
const input = document.querySelector(".new-todo"), list = document.querySelector(".todo-list");
const footer = document.querySelector(".footer"), clear = document.querySelector(".clear-completed");
function render() {
  const rows = [...list.children], left = rows.filter((row) => !row.querySelector("input").checked).length;
  footer.hidden = rows.length === 0;
  document.querySelector(".todo-count").textContent = left + " item" + (left === 1 ? "" : "s") + " left";
  clear.hidden = rows.length === left;
}
input.addEventListener("change", () => {
  if (!input.value.trim()) return;
  const row = document.createElement("li");
  row.innerHTML = '<input class="toggle" type="checkbox"><label></label>';
  row.querySelector("label").textContent = input.value;
  row.querySelector("input").addEventListener("change", render);
  list.append(row); input.value = ""; render();
});
</script>""".encode()

        async def fixture(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            _write_response(writer, page_html, headers=b"Content-Type: text/html; charset=utf-8\r\n")
            await writer.drain()
            writer.close()

        def find(data, by, value):
            return next(item["id"] for item in data["page"]["catalog"]
                        if item["locator"]["by"] == by and item["locator"]["value"] == value)

        class ScriptedPlanner:
            def __init__(self, extra=None):
                self.calls = []
                self.extra = extra or {}

            async def ask(self, _system, data, _phase):
                self.calls.append(data)
                if data["round"] == 1:
                    field = find(data, "placeholder", "What needs to be done?")
                    return {"steps": [{"op": "fill", "target": field}, {"op": "press", "target": field, **self.extra}]}
                return {"steps": [{"op": "check", "target": find(data, "css", "input.toggle")}]}

        server = await asyncio.start_server(fixture, "127.0.0.1", 0)
        target = Target(base_url=f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
        reqs = parse_requirements("清除已完成任务后，计数显示剩余数量。")
        async with server, open_browser(target) as browser:
            context = await isolated_context(browser, target)
            try:
                page = await open_page(context)
                await check_page(page, target)
                planner = ScriptedPlanner()
                snapshot, actions = await explore_page(planner, reqs, page, target, await observe(page))
                self.assertEqual(actions, 3)
                self.assertEqual([step["op"] for step in planner.calls[1]["performed"]], ["fill", "press"])
                await expect(page.locator(".todo-list li")).to_have_text("验收探索样本")
                locators = [item["locator"] for item in snapshot["catalog"]]
                for expected in ({"by": "css", "value": "ul.todo-list"}, {"by": "css", "value": "span.todo-count"},
                                 {"by": "role", "value": "button", "name": "Clear completed"}):
                    self.assertIn(expected, locators)

                await check_page(page, target)
                with self.assertRaises(WorkbenchError):
                    await explore_page(ScriptedPlanner({"value": "Tab"}), reqs, page, target, await observe(page))
            finally:
                await context.close()


if __name__ == "__main__":
    unittest.main()
