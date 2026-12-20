from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from acceptance_agent.demo import counter_plan, demo_plan, sample_asset
from acceptance_agent.evidence import Run, digest
from acceptance_agent.review import counterexample, inspect_plan, propose, strengthen
from acceptance_agent.schema import Case, Plan, Requirement, Target, WorkbenchError
from acceptance_agent.workflow import Finding, validated
from tools.benchmark import FAULTS, SUITES, assets, summarize
from tools.benchmark_cases import step


def one(text, steps):
    return Plan(cases=[Case(requirement=Requirement(id="R1", text=text), steps=steps)])


class ReviewTests(unittest.TestCase):
    def test_counterexample_is_a_distinct_positive_match(self):
        for text in ["0 items left", "12.50 元", "¥12.50", "已支付", "paid"]:
            sample = counterexample(text)
            self.assertNotEqual(text, sample)
            self.assertIn(text, sample)
        self.assertEqual(counterexample("0 items left"), "10 items left")

    def test_only_the_chosen_check_changes(self):
        old = counter_plan()
        self.assertEqual(inspect_plan(old)["suggested"], ["R1.4.substring", "R2.6.substring"])
        revised = strengthen(old, ["R2.6.substring"])
        self.assertEqual(revised.cases[1].steps[5].op, "assert_text")
        self.assertEqual(old.cases[1].steps[5].op, "assert_contains")
        self.assertEqual(revised.cases[0], old.cases[0])
        self.assertEqual(revised.cases[1].steps[:5], old.cases[1].steps[:5])
        self.assertNotIn("R2.6.substring", inspect_plan(revised)["suggested"])

    def test_no_replacement_for_composite_text_or_unquoted_fragment(self):
        for text in ["订单区域包含“已付款”", "提示已付款"]:
            plan = one(text, [step("assert_contains", "#detail", "已付款")])
            self.assertEqual(inspect_plan(plan)["suggested"], [])
            self.assertEqual(len(inspect_plan(plan)["findings"]), 1)

    def test_a_following_exact_match_settles_the_substring_risk(self):
        risky = [step("assert_contains", "#count", "0 items left")]
        covered = one("计数显示“0 items left”", [*risky, step("assert_text", "#count", "0 items left")])
        self.assertEqual(inspect_plan(covered)["findings"], [])
        # An action in between changes the page, so the earlier substring check stays a risk.
        later = one("计数显示“0 items left”", [*risky, step("click", "#clear"), step("assert_text", "#count", "0 items left")])
        self.assertEqual(inspect_plan(later)["suggested"], ["R1.1.substring"])
        other = one("计数显示“0 items left”", [*risky, step("assert_text", "#total", "0 items left")])
        self.assertEqual(inspect_plan(other)["suggested"], ["R1.1.substring"])

    def test_ignore_user_data_and_reject_arbitrary_replacements(self):
        sample = one("添加任务 A1", [step("fill", "#input", "A1"), step("assert_contains", "#list", "A1")])
        self.assertEqual(inspect_plan(sample)["findings"], [])
        for choices in [[], ["R2.3.click"], ["R2.6.substring"] * 2]:
            with self.assertRaises(WorkbenchError):
                strengthen(counter_plan(), choices)

    def test_flags_incomplete_coverage(self):
        plan = one("筛选只显示“已付款”", [step("assert_visible", "#item", True), step("click", "#filter")])
        self.assertEqual({r["code"] for r in inspect_plan(plan)["findings"]}, {"tail", "missing", "exclusion"})
        self.assertFalse(inspect_plan(demo_plan())["findings"])

    def test_revision_preserves_parent_and_refuses_stale_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plan = counter_plan()
            run = Run(root, Target(base_url="http://localhost:80"), [c.requirement for c in plan.cases], "plan")
            run.save_plan(plan)
            run.finish("planned")
            args = [root, run.data["id"]]
            before = digest(run.path / "plan.json")
            with self.assertRaises(WorkbenchError):
                propose(*args, "a" * 64, ["R2.6.substring"])
            child = propose(*args, before, ["R2.6.substring"])
            self.assertEqual(child.data["state"], "planned")
            self.assertNotEqual(child.data["plan_sha256"], before)
            self.assertEqual(child.data["source_id"], run.data["id"])
            self.assertEqual(digest(run.path / "plan.json"), before)
            self.assertEqual(child.data["model_calls"], [])
            self.assertIn("revision", json.loads((child.path / "result.json").read_bytes()))

    def test_model_advice_cannot_inject_execution_or_drop_requirements(self):
        requirements = [Requirement(id="R1", text="状态")]
        for items in [[], [{"id":"R2","suggestion":"","risk":""}],
                      [{"id":"R1","risk":"","suggestion":"","op":"click"}]]:
            with self.assertRaises((WorkbenchError, ValueError)):
                validated({"items": items}, Finding, requirements)

    def test_each_mutation_changes_only_one_asset(self):
        for app in SUITES:
            original = assets(app, None)
            for fault in FAULTS[app]:
                updated = assets(app, fault)
                self.assertEqual([key for key in original if original[key] != updated[key]], ["/" + fault[1]])
        self.assertIsNone(sample_asset("/counter/../.model.json"))
        self.assertNotEqual(sample_asset("/counter/template.js"), sample_asset("/normal/template.js"))

    def test_count_failed_variants_once_not_failed_steps(self):
        arm = dict(failed=["R1", "R2"], seconds=1, calls=0)
        summary = summarize([dict(size=5, fault="错报", original=arm, reviewed=arm)])
        self.assertEqual(summary["original"]["caught"], 1)
        self.assertEqual(summary["reviewed"]["false_positives"], 0)
