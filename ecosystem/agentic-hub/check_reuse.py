"""Exercise the uploadable Skill on frozen plans from three independent libraries."""
import json
from pathlib import Path
from test_reviewer import ReviewerTest


def check():
    results = []
    reviewer = ReviewerTest("test_examples")
    inputs = Path(__file__).resolve().parents[2] / "docs" / "r4" / "plans"
    for path in sorted(inputs.glob("*.json")):
        plan = json.loads(path.read_bytes())
        initial = reviewer.run_plan(path.read_bytes())
        assert initial["cases"] == 2 and not initial["findings"]
        variants = []
        for case in plan["cases"]:
            step = case["steps"][-1]
            assert step["op"] == "assert_text"
            step["op"] = "assert_contains"
            findings = reviewer.run_plan(plan)["findings"]
            step["op"] = "assert_text"
            expected = step["value"]
            other = None
            if findings:
                finding, = findings
                other = finding["counterexample"]
                assert expected in other and expected != other
            variants.append(dict(requirement=case["requirement"]["id"], weakened_step=len(case["steps"]),
                                 counterexample=other, expected=expected))
        results.append(dict(plan=path.name, sha256=initial["sha256"], original_findings=0,
                            synthetic_controls=variants))
    if len(results) != 6:
        raise RuntimeError("Expected six frozen plans")
    return results


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False, indent=2))
