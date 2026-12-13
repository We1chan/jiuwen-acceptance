from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "acceptance_agent", *args], capture_output=True, text=True, encoding="utf-8", timeout=180,
    )


class CommandLineTests(unittest.TestCase):
    def test_demo_run_replays_on_the_fixed_board_from_the_command_line(self):
        with tempfile.TemporaryDirectory() as runs:
            broken = _cli("demo", "--variant", "broken", "--runs-dir", runs)
            self.assertEqual(broken.returncode, 1, broken.stderr)
            first = json.loads(broken.stdout)
            self.assertEqual(first["summary"]["failed"], 1)

            fixed = _cli("replay", first["id"], "--variant", "fixed", "--runs-dir", runs)
            self.assertEqual(fixed.returncode, 0, fixed.stderr)
            second = json.loads(fixed.stdout)
            self.assertEqual(second["summary"]["passed"], 5)
            self.assertEqual((second["source_id"], second["plan_sha256"]), (first["id"], first["plan_sha256"]))

            plan = Path(runs, second["id"], "plan.json")
            plan.write_text(plan.read_text(encoding="utf-8") + " ", encoding="utf-8")
            edited = _cli("replay", second["id"], "--runs-dir", runs)
            self.assertEqual(edited.returncode, 2)
            self.assertIn("原计划尚未归档或文件已修改", edited.stderr)


if __name__ == "__main__":
    unittest.main()
