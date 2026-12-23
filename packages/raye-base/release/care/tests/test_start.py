# SPDX-License-Identifier: GPL-3.0-or-later
"""Starts that never reach the sign-in screen: counted, repaired at the
third, taken back to the last state that worked at the fourth, once."""
import os
import subprocess
import time
import unittest

from test_care import HELPER, Care as Fixture

NOW = int(time.time())
GOOD = NOW - 5000


class Start(Fixture):
    def setUp(self):
        super().setUp()
        self.put("etc/snapper/configs/root", "")
        self.put("var/lib/dpkg/status", "changed after the last good start")
        self.points([(3, GOOD - 9000), (4, GOOD + 100), (5, GOOD + 200)])
        self.program("date", 'exec /usr/bin/date "$@"')
        self.program("snapshot-restore", 'echo done')
        self.program("plymouth", "")
        self.program("loginctl", 'cat "$ROOT/sessions"')
        self.put("sessions", "")

    def points(self, points):
        rows = "\n".join(f"{n},{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))}" for n, t in points)
        self.program("snapper", f'case "$*" in *list*) printf "number,date\\n0,\\n{rows}\\n" ;; esac')

    def starts(self, failed, *more):
        self.put("var/log/raye/care/starts", f"good\t{GOOD}\n"
                 + "".join(f"begin\t{NOW - 1000 + i}\tboot{i}\n" for i in range(failed)) + "".join(more))

    def went_back(self):
        return self.calls("snapshot-restore")

    def restarted(self):
        return [c for c in self.calls("systemctl") if c.endswith(" reboot")]

    def test_the_first_two_failures_change_nothing(self):
        for failed in (0, 1):
            self.starts(failed)
            self.look("start-count")
            self.look("start-repair")
            self.assertEqual((self.went_back(), self.restarted(), self.calls("systemd-run")), ([], [], []))
        self.assertEqual(len(self.lines("var/log/raye/care/starts")), 3)

    def test_the_third_finishes_a_cut_update_and_goes_on(self):
        self.starts(2)
        self.put("packages", "iF \n")
        self.program("systemd-run", 'echo "ii " > "$ROOT/packages"')
        self.look("start-count")
        self.look("start-repair")
        self.assertEqual(self.history(), [("RAYE-UPD-01", "repaired")])
        self.assertEqual((self.went_back(), self.restarted()), ([], []))
        self.assertIn("plymouth display-message --text=raye:repairing", self.calls("plymouth"))

    def test_the_fourth_goes_back_to_what_worked_and_restarts(self):
        self.starts(3)
        self.look("start-count")
        self.look("start-repair")
        # the first point after the last good start: before the change
        self.assertEqual(self.went_back(), ["snapshot-restore go-back 4"])
        self.assertEqual(len(self.restarted()), 1)
        self.assertEqual(self.lines("var/log/raye/care/starts")[-1][0], "back")

    def test_it_takes_the_newest_older_point_when_there_is_no_other(self):
        self.points([(2, GOOD - 9000), (3, GOOD - 100)])
        self.starts(3)
        self.look("start-count")
        self.look("start-repair")
        self.assertEqual(self.went_back(), ["snapshot-restore go-back 3"])

    def test_the_graphics_and_kernel_trials_go_first(self):
        for word in ("nomodeset", "amdgpu.dc=0", "raye.gfx_try=0"):
            self.starts(3)
            self.put("proc/cmdline", f"ro {word}\n")
            self.look("start-count")
            self.look("start-repair")
            self.assertEqual(self.went_back(), [], word)
        self.put("proc/cmdline", "ro\n")
        self.starts(3)
        self.put("var/lib/raye-kernel/trial", "x")
        self.look("start-count")
        self.look("start-repair")
        self.assertEqual(self.went_back(), [])

    def test_it_never_goes_back_twice(self):
        self.starts(4, f"back\t{NOW - 10}\t{GOOD + 100}\n")
        self.look("start-count")
        self.look("start-repair")
        self.assertEqual((self.went_back(), self.restarted()), ([], []))

    def test_nothing_changed_since_the_last_good_start_no_going_back(self):
        self.starts(3)
        os.utime(self.root / "var/lib/dpkg/status", (GOOD - 50,) * 2)
        self.look("start-count")
        self.look("start-repair")
        self.assertEqual((self.went_back(), self.restarted()), ([], []))

    def test_no_restart_when_going_back_failed(self):
        self.program("snapshot-restore", "echo error failed; exit 1")
        self.starts(3)
        self.look("start-count")
        self.look("start-repair")
        self.assertEqual(self.restarted(), [])

    def test_a_pc_that_never_had_a_good_start_is_not_taken_back(self):
        self.put("var/log/raye/care/starts", "".join(f"begin\t{NOW - 9 + i}\tb{i}\n" for i in range(3)))
        self.look("start-count")
        self.look("start-repair")
        self.assertEqual(self.went_back(), [])

    def test_a_start_that_installs_updates_or_goes_back_does_not_count(self):
        self.starts(3)
        before = self.lines("var/log/raye/care/starts")
        (self.root / "system-update").symlink_to("/var/lib/raye-update")
        self.look("start-count")
        self.look("start-repair")
        (self.root / "system-update").unlink()
        self.put("proc/cmdline", "ro raye.go-back=3\n")
        self.look("start-count")
        self.look("start-repair")
        self.assertEqual(self.lines("var/log/raye/care/starts"), before)
        self.assertEqual(self.went_back(), [])

    def test_the_sign_in_screen_makes_it_a_good_start(self):
        self.starts(2)
        self.look("start-count")
        self.look("started")
        self.assertEqual(self.lines("var/log/raye/care/starts")[0], ("good", str(GOOD)), "no screen yet")
        self.put("sessions", "1 120 sddm seat0 - greeter - no -\n")
        self.look("started")
        left = self.lines("var/log/raye/care/starts")
        self.assertEqual((len(left), left[0][0]), (1, "good"))
        self.assertGreaterEqual(int(left[0][1]), NOW)

    def test_after_going_back_the_person_is_told_what_was_undone(self):
        self.starts(4, f"back\t{NOW - 10}\t{GOOD + 100}\n")
        self.put("sessions", "1 120 sddm seat0 - greeter - no -\n")
        self.look("started")
        self.assertEqual(self.history(), [("RAYE-START-02", "repaired")])
        self.assertEqual(self.lines("run/raye/care/started"), [("RAYE-START-02", "repaired", str(GOOD + 100))])
        shown = self.tell()
        self.assertEqual(len(shown), 1)
        self.assertTrue(shown[0].endswith(f"show RAYE-START-02 {GOOD + 100}"), shown)

    def test_after_a_repair_at_the_start_the_person_is_told(self):
        self.starts(3)
        self.put("sessions", "1 120 sddm seat0 - greeter - no -\n")
        self.look("started")
        self.assertEqual(self.history(), [("RAYE-START-01", "repaired")])


for name in dir(Fixture):       # the fixture's own tests run in test_care
    if name.startswith("test_"):
        setattr(Start, name, None)
del Fixture

if __name__ == "__main__":
    unittest.main()
