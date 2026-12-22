# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-memory-budget: idle memory may not rise 3 % above the last version."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "raye-memory-budget"


class Budget(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.budget = self.root / "budget.json"

    def results(self, name, used, held, ram=4096, runs=3):
        folder = self.root / name
        folder.mkdir()
        for run in range(1, runs + 1):
            (folder / f"idle-{ram}-{run}.json").write_text(
                json.dumps({"summary": {"used_mib": used, "held_mib": held}}))
        return folder

    def tool(self, *args):
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--budget", str(self.budget), *map(str, args)],
            capture_output=True, text=True, timeout=30)

    def recorded(self):
        self.tool("record", self.results("old", 1000, 600), "--version", "3.0.1")

    def test_three_percent_more_passes(self):
        self.recorded()
        done = self.tool("check", self.results("new", 1030, 618))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_more_than_three_percent_fails_and_names_the_number(self):
        self.recorded()
        done = self.tool("check", self.results("new", 1000, 619))
        self.assertEqual(done.returncode, 1)
        self.assertIn("held_mib at 4096 MB: 619 > 600", done.stdout)

    def test_a_size_that_was_not_measured_fails(self):
        self.recorded()
        done = self.tool("check", self.results("new", 900, 500, ram=1024))
        self.assertEqual(done.returncode, 1)
        self.assertIn("4096", done.stdout)

    def test_one_reading_is_not_enough(self):
        self.recorded()
        done = self.tool("check", self.results("new", 900, 500, runs=1))
        self.assertEqual(done.returncode, 1)

    def test_no_results_fail(self):
        self.recorded()
        self.assertEqual(self.tool("check", self.root / "nowhere").returncode, 1)

    def test_the_budget_does_not_go_up_by_itself(self):
        self.recorded()
        higher = self.results("new", 1100, 700)
        self.assertEqual(self.tool("record", higher, "--version", "4.0").returncode, 1)
        self.assertEqual(json.loads(self.budget.read_text())["version"], "3.0.1")
        done = self.tool("record", higher, "--version", "4.0", "--allow-higher")
        self.assertEqual(done.returncode, 0)


if __name__ == "__main__":
    unittest.main()
