#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-care check | fix: what "Check my PC" in Settings runs."""
import subprocess
import unittest

import test_care
from test_care import HELPER


class Page(test_care.Care):
    """The same stand-in PC as the checks that run by themselves."""

    def ask(self, *words):
        done = subprocess.run([HELPER, "raye-care", "--test-root", str(self.root), *words],
                              capture_output=True, text=True, timeout=30, env={"PATH": "/usr/bin:/bin"})
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.splitlines()

    def problems(self):
        return [line for line in self.ask("check") if " problem " in line]

    def test_a_healthy_pc_has_a_line_for_each_check_and_changes_nothing(self):
        said = self.ask("check")
        begun = [line.split()[1] for line in said if line.startswith("begin ")]
        self.assertGreaterEqual(len(begun), 9)
        self.assertEqual([line for line in said if line.startswith("check ")], [f"check {name} ok" for name in begun])
        self.assertEqual([c for c in self.calls("systemctl") if " show " not in c], [])
        self.assertFalse((self.root / "var/log/raye").exists())

    def test_the_page_says_what_can_be_repaired(self):
        self.unit("NetworkManager", "failed", result="exit-code")
        self.assertEqual(self.problems(), ["check network-service problem care-network admin"])

    def test_a_click_repairs_although_todays_tries_are_used(self):
        self.unit("NetworkManager", "failed", result="exit-code")
        self.put("broken", "")
        self.look()
        self.assertEqual(self.open(), [("RAYE-NET-02", "failed")])
        (self.root / "broken").unlink()
        self.assertEqual(self.ask("fix", "care-network"), ["fixed care-network"])
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.history()[-1], ("RAYE-NET-02", "repaired"))
        # what is repaired is not said again
        self.assertEqual(self.open(), [])

    def test_a_repair_that_does_not_help_says_so(self):
        self.unit("NetworkManager", "failed", result="exit-code")
        self.put("broken", "")
        self.assertEqual(self.ask("fix", "care-network"), ["failed care-network"])
        self.assertEqual(self.history(), [("RAYE-NET-02", "failed")])

    def test_nothing_is_repaired_without_a_problem(self):
        self.assertEqual(self.ask("fix", "care-updates", "care-network"), ["fixed care-updates", "fixed care-network"])
        self.assertEqual((self.calls("snapper"), self.calls("systemd-run"), self.history()), ([], [], []))

    def test_no_restore_point_no_repair_of_the_system(self):
        self.put("etc/snapper/configs/root", "")
        self.program("snapper", "exit 1")
        self.put("packages", "iF \n")
        self.assertEqual(self.ask("fix", "care-updates"), ["failed care-updates"])
        self.assertEqual(self.calls("systemd-run"), [])

    def test_a_disk_that_stopped_saving_is_only_advice(self):
        self.put("proc/1/mounts", "/dev/sda2 / btrfs ro,noatime 0 0\n")
        self.assertEqual(self.problems(), ["check disk-health problem copy-files none"])

    def test_the_mounts_are_read_without_an_administrator(self):
        (self.root / "proc/1/mounts").unlink()
        self.put("proc/self/mounts", "/dev/sda2 / btrfs ro,noatime 0 0\n")
        self.assertEqual(self.problems(), ["check disk-health problem copy-files none"])

    def test_an_unknown_name_repairs_nothing(self):
        self.assertEqual(self.ask("fix", "care-$(id)", "../x"), ["failed care-$(id)", "failed ../x"])


def load_tests(loader, _tests, _pattern):
    # only the tests of this file: the parent's run in test_care
    suite = unittest.TestSuite()
    for name in sorted(vars(Page)):
        if name.startswith("test_"):
            suite.addTest(Page(name))
    return suite


if __name__ == "__main__":
    unittest.main()
