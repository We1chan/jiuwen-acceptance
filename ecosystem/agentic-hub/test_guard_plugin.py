"""Offline tests for the JiuwenSwarm plugin, outside its upload folder. Run with .swarm-venv, which has openjiuwen."""
import asyncio
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

from openjiuwen.core.foundation.llm.schema.message import ToolMessage
from openjiuwen.core.sys_operation.cwd import set_cwd

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
PLUGIN = "jiuwen-acceptance-guard"
plan_review = importlib.import_module(f"{PLUGIN}.tools.plan_review")
source_scan = importlib.import_module(f"{PLUGIN}.tools.source_scan")
gaps = importlib.import_module(f"{PLUGIN}.tools.check_test_gaps_tool")
rail = importlib.import_module(f"{PLUGIN}.rails.passed_tests_rail")
EXAMPLE = HERE / "jiuwen-acceptance-reviewer" / "references" / "example.json"


def invoke(**inputs):
    return asyncio.run(gaps.CheckTestGapsTool().invoke(inputs))


def summary(findings):
    return [(f["line"], f["code"], f.get("counterexample")) for f in findings]


class PlanTest(unittest.TestCase):
    def test_same_findings_as_the_published_skill(self):
        spec = importlib.util.spec_from_file_location("skill_review", HERE / "jiuwen-acceptance-reviewer/scripts/review.py")
        skill = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(skill)
        plan = json.loads(EXAMPLE.read_bytes())
        self.assertEqual(len(plan_review.review_plan(plan)["findings"]), 5)
        self.assertEqual(plan_review.review_plan(plan)["findings"], skill.review(plan)["findings"])

    def test_cases_described_in_text(self):
        steps = [{"op": "click"}, {"op": "assert_contains", "value": "22.00 元"}]
        report = invoke(cases=[{"id": "R1", "requirement": "用券后应付金额显示“22.00 元”", "steps": steps}])
        self.assertTrue(report["success"])
        self.assertEqual([(f["step"], f["counterexample"]) for f in report["findings"]], [(2, "122.00 元")])
        steps[1]["op"] = "assert_text"
        self.assertEqual(invoke(cases=[{"id": "R1", "requirement": "x", "steps": steps}])["findings"], [])


class SourceTest(unittest.TestCase):
    def test_python_contains(self):
        report = source_scan.scan_python(
            'def test_total(page):\n'
            '    page.click("#pay")\n'
            '    assert "22.00" in page.inner_text("#total")\n'
            '    expect(page.locator("#left")).to_contain_text(["0 items left", "Your cart"])\n'
            '    assert "paid" in {"paid", "open"}\n'
            '    assert "paid" in allowed_states\n'
            '    assert page.inner_text("#total") == "22.00"\n'
            'class T:\n'
            '    def test_api(self):\n'
            '        self.assertIn("paid", response.json()["status"])\n'
            '        self.assertIn(3, response.text)\n'
        )
        self.assertEqual(report["tests"], 2)
        self.assertEqual(
            summary(report["findings"]),
            [(3, "substring", "122.00"), (4, "substring", "10 items left"), (10, "substring", "unpaid")],
        )

    def test_python_unchecked_action(self):
        def codes(body):
            source = "async def test_it(page):\n" + "".join(f"    {line}\n" for line in body)
            return summary(source_scan.scan_python(source)["findings"])

        saved = 'assert page.inner_text("#s") == "已保存"'
        self.assertEqual(codes(["await page.click('#s')", saved, "await page.reload()"]), [(4, "tail", None)])
        self.assertEqual(codes(["await page.reload()", saved]), [])
        self.assertEqual(codes(["page.click('#s')", "assert_saved(page)"]), [])
        self.assertEqual(codes(["page.click('#s')", "expect(page).to_have_url('/')"]), [])
        self.assertEqual(codes(["with pytest.raises(Error):", "    page.click('#s')"]), [])
        self.assertEqual(codes(["value = compute()"]), [])
        self.assertEqual(codes(["array.fill(0)"]), [])
        self.assertEqual(codes(["self.page.get_by_role('button').click()"]), [])
        self.assertEqual(codes(["from selenium import webdriver", "button.click()"]), [(3, "tail", None)])

    def test_numbers_inside_a_phrase_are_not_flagged(self):
        source = 'def test_it(page):\n    assert "there are 2 items" in page.content()\n'
        self.assertEqual(source_scan.scan_python(source)["findings"], [])

    def test_script_contains(self):
        report = source_scan.scan_script(
            "test('total', async ({ page }) => {\n"
            "  await expect(page.locator('#total')).toContainText('22.00');\n"
            "  // await expect(page.locator('#total')).toContainText('33.00');\n"
            "  await expect(page.locator('#total')).toHaveText('22.00');\n"
            "});\n"
            'it("status", () => {\n'
            '  cy.get("#s").should("contain", "paid");\n'
            "  expect(await el.textContent()).toContain(`0 items left`);\n"
            "  expect(ids).toContain('7');\n"
            "});\n"
        )
        self.assertEqual(report["tests"], 2)
        self.assertEqual(
            [(f["line"], f["test"], f["check"], f["counterexample"]) for f in report["findings"]],
            [(2, "total", "toContainText", "122.00"), (7, "status", "should", "unpaid"),
             (8, "status", "toContain", "10 items left")],
        )


class ToolTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_folder(self):
        loose = 'def test_a(page):\n    assert "22.00" in page.content()\n'
        self.write("tests/test_a.py", loose)
        self.write("tests/helper.py", loose)
        self.write("node_modules/x/test_b.py", loose)
        self.write("tests/test_broken.py", "def test_(:\n")
        self.write("web/pay.spec.ts", "test('p', () => { expect(l).toContainText('5 items') })\n")
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        report = invoke(path=str(self.root))
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}, before)
        self.assertEqual((report["files"], report["tests"], report["total_findings"]), (2, 2, 2))
        self.assertEqual([f["file"] for f in report["findings"]], ["tests/test_a.py", "web/pay.spec.ts"])
        self.assertEqual(report["skipped"], [{"file": "tests/test_broken.py", "reason": "Python 语法有误（第 1 行）"}])

    def test_relative_path_follows_the_conversation(self):
        self.write("plan.json", EXAMPLE.read_text(encoding="utf-8"))

        async def run():
            set_cwd(str(self.root))
            return await gaps.CheckTestGapsTool().invoke({"path": "plan.json"})

        self.assertEqual(asyncio.run(run())["total_findings"], 5)

    def test_bad_input_is_reported(self):
        self.write("bad.json", "{")
        self.write("twice.json", '{"cases":[],"cases":[]}')
        self.write("gbk_test.py", "")
        (self.root / "gbk_test.py").write_bytes("名".encode("gbk"))
        (self.root / "big.py").write_bytes(b"#" * (gaps.MAX_BYTES + 1))
        self.write("notes.txt", "x")
        (self.root / "empty").mkdir()
        for inputs in ({}, {"path": "a", "cases": [{}]}, {"path": 3}, {"cases": "x"}, {"cases": [1]},
                       *({"path": str(self.root / name)} for name in
                         ("bad.json", "twice.json", "gbk_test.py", "big.py", "notes.txt", "empty", "missing.py"))):
            with self.subTest(inputs=str(inputs)[-30:]):
                report = invoke(**inputs)
                self.assertFalse(report["success"])
                self.assertTrue(report["error"])


class RailTest(unittest.TestCase):
    def after(self, name, args, output, language="cn"):
        guard = rail.PassedTestsRail()
        guard.init(SimpleNamespace(system_prompt_builder=SimpleNamespace(language=language)))
        inputs = SimpleNamespace(tool_name=name, tool_args=args, tool_msg=ToolMessage(content=output, tool_call_id="c1"))
        asyncio.run(guard.after_tool_call(SimpleNamespace(inputs=inputs)))
        self.assertEqual(inputs.tool_msg.tool_call_id, "c1")
        self.assertTrue(inputs.tool_msg.content.startswith(output))
        return inputs.tool_msg.content[len(output):]

    def test_passed_runs(self):
        for command, output in (
            ("python -m pytest -q", "3 passed in 0.12s"),
            ("cd web && npx playwright test", "  12 passed (8.1s)"),
            ("python -m unittest discover", "Ran 4 tests in 0.1s\n\nOK"),
            ("npm test", "Tests:       5 passed, 5 total"),
            ("npx cypress run", "All specs passed!"),
        ):
            with self.subTest(command):
                self.assertIn("check_test_gaps", self.after("bash", json.dumps({"command": command}), output))
        self.assertIn("Before reporting", self.after("powershell", {"command": "pytest"}, "1 passed", "en"))

    def test_other_output_is_untouched(self):
        for name, args, output in (
            ("bash", {"command": "pytest"}, "1 failed, 3 passed"),
            ("bash", {"command": "pytest"}, "2 passed, 1 error"),
            ("bash", {"command": "pytest"}, "no tests ran"),
            ("bash", {"command": "python -m unittest"}, "FAILED (failures=1)"),
            ("bash", {"command": "cat result.log"}, "3 passed"),
            ("read_file", {"command": "pytest"}, "3 passed"),
            ("bash", "not json", "3 passed"),
            ("bash", None, "3 passed"),
        ):
            with self.subTest(output):
                self.assertEqual(self.after(name, args, output), "")


if __name__ == "__main__":
    unittest.main()
