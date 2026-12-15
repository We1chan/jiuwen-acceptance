"""Offline regression tests for the standalone Hub skill, outside its upload folder."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent / "jiuwen-acceptance-reviewer"
SAMPLE = ROOT / "references" / "example.json"
SCRIPT = ROOT / "scripts" / "review.py"


class ReviewerTest(unittest.TestCase):
    def run_plan(self, plan, valid=True):
        data = plan if isinstance(plan, bytes) else json.dumps(plan).encode("utf-8")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "plan.json"
            path.write_bytes(data)
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPT), str(path)],
                cwd=work, capture_output=True, timeout=15,
            )
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(list(Path(work).iterdir()), [path])
        if valid:
            self.assertEqual(result.returncode, 0, result.stderr)
            parsed = json.loads(result.stdout)
            self.assertEqual(parsed["sha256"], hashlib.sha256(data).hexdigest())
            return parsed
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertEqual(result.stdout, b"")

    def test_examples(self):
        report = self.run_plan(SAMPLE.read_bytes())
        self.assertEqual(report["cases"], 6)
        self.assertEqual([r["risks"] for r in report["matrix"]], [1, 1, 1, 1, 1, 0])
        self.assertEqual(
            [(f["id"], f["code"], f.get("counterexample")) for f in report["findings"]],
            [("R1", "substring", "10 items left"), ("R2", "substring", "122.00 元"),
             ("R3", "exclusion", None), ("R4", "tail", None), ("R5", "substring", "unpaid")],
        )

    def test_reviewed_controls(self):
        plan = json.loads(SAMPLE.read_bytes())
        for case in plan["cases"]:
            for step in case["steps"]:
                if step["op"] == "assert_contains":
                    step["op"] = "assert_text"
        plan["cases"][2]["steps"].append({"op": "assert_count", "value": 1})
        plan["cases"][3]["steps"].append({"op": "assert_text", "value": "已保存"})
        self.assertEqual(self.run_plan(plan)["findings"], [])

    def test_intentional_substring(self):
        case = json.loads(SAMPLE.read_bytes())["cases"][0]
        case["requirement"]["text"] = "提示应包含“0 items left”"
        finding = self.run_plan({"cases": [case]})["findings"][0]
        self.assertIsNone(finding["candidate"])

    def test_checkbox(self):
        case = {"requirement": {"id": "X", "text": "检查勾选状态"},
                "steps": [{"op": "check"}, {"op": "assert_visible", "value": True}]}
        plan = {"cases": [case]}
        self.assertEqual([f["code"] for f in self.run_plan(plan)["findings"]], ["checked"])
        case["steps"].append({"op": "assert_checked", "value": True})
        self.assertEqual(self.run_plan(plan)["findings"], [])

    def test_reject_malformed_input(self):
        cases = json.loads(SAMPLE.read_bytes())["cases"]
        bad_type = copy.deepcopy(cases[0])
        bad_type["steps"] = [{"op": "assert_count", "value": True}]
        for bad in (b"{}", b'{"cases":[false]}', b'{"cases":[],"cases":[]}', b"\xff",
                    b" " * 2097153, {"cases": [cases[0], cases[0]]}, {"cases": [bad_type]}):
            with self.subTest(size=len(bad)):
                self.run_plan(bad, valid=False)


if __name__ == "__main__":
    unittest.main()
