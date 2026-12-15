import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from acceptance_agent.coach import diagnose, probes, recall, signature
from acceptance_agent.review import inspect_plan
from acceptance_agent.schema import Case, Locator, Requirement, Plan, Selector, Step


class CoachTests(unittest.TestCase):
    def test_evidence_categories(self):
        for status, msg, actual, code in [
            ("error", "定位器匹配多个元素", "", "locator"),
            ("error", "截图失败", "", "environment"),
            ("error", "未知情况", "", "unresolved"),
            ("failed", "", "控件不存在", "unresolved"),
            ("failed", "", "已完成", "contract"),
            ("failed", "", "未开始", "difference"),
        ]:
            with self.subTest(code=code):
                step = dict(op="assert_text", status=status, expected="待处理", actual=actual, message=msg)
                case = dict(id="R1", status=status, text="应显示“已完成”", steps=[step])
                self.assertEqual(diagnose({"cases": [case]})[0]["code"], code)

    def test_supplement_preserves_inputs_and_assertions(self):
        loc = Locator(selector=Selector(by="test_id", value="field"))
        steps = [Step(op="fill", locator=loc, value="1"), Step(op="press", locator=loc, value="Enter"),
                 Step(op="assert_visible", locator=loc, value=True),
                 Step(op="check", locator=loc), Step(op="assert_enabled", locator=loc, value=True)]
        case = Case(requirement=Requirement(id="R1", text="提交并勾选"), steps=steps)
        plan = Plan(cases=[case])
        before = plan.model_dump_json()
        items = probes(plan)
        self.assertEqual(set(items), {"R1.2.assert_value", "R1.4.assert_checked"})
        for k, (_, child) in items.items():
            i = int(k.split(".")[1])
            self.assertEqual(child.steps[i].value, "" if i == 2 else True)
            self.assertEqual(child.steps[:i]+child.steps[i+1:], steps)
            self.assertFalse(probes(Plan(cases=[child])))
        self.assertEqual(plan.model_dump_json(), before)

    def test_skip_duplicate_and_isolate_history(self):
        loc = Locator(selector=Selector(by="test_id", value="amount"))
        case = Case(requirement=Requirement(id="R1", text="金额为“3.34”"),
                    steps=[Step(op="assert_contains", locator=loc, value="3.34")])
        plan = Plan(cases=[case])
        source = dict(review=inspect_plan(plan), target={"base_url": "http://localhost:1234/"})
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / ".review-history"
            folder.mkdir()
            (folder / signature(source, case.steps[0])).touch()
            self.assertEqual(len(recall(root, source, plan)), 1)
            source["target"]["base_url"] = "http://localhost:1235/"
            self.assertFalse(recall(root, source, plan))
        case.steps.append(Step(op="assert_text", locator=loc, value="3.34"))
        self.assertFalse(probes(plan))
