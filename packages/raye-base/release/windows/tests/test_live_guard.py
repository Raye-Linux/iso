"""D2 (2026-12-09): in the live session, preparing Wine took four cores and the
installer's typing landed in the wrong fields minutes later. Background work
of Raye does not run in the live session (boot=casper), and the live's own
disk check runs at the lowest priority."""

import pathlib
import unittest

RELEASE = pathlib.Path(__file__).resolve().parents[2]


class LiveGuard(unittest.TestCase):
    def test_the_windows_preparation_skips_the_live_session(self):
        for unit in ("windows/raye-windows-prepare.service", "windows/raye-windows-components.service"):
            with self.subTest(unit=unit):
                text = (RELEASE / unit).read_text()
                self.assertIn("ConditionKernelCommandLine=!boot=casper", text)

    def test_the_live_disk_check_runs_at_the_lowest_priority(self):
        text = (RELEASE / "boot/casper-md5check.service.d/raye-idle.conf").read_text()
        for line in ("Nice=19", "IOSchedulingClass=idle", "CPUSchedulingPolicy=idle"):
            self.assertIn(line, text)


if __name__ == "__main__":
    unittest.main()
