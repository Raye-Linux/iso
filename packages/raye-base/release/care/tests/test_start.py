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

    def test_one_start_counts_once(self):
        self.starts(1)
        self.look("start-count")
        self.look("start-count")
        self.assertEqual([line[0] for line in self.lines("var/log/raye/care/starts")], ["good", "begin", "begin"])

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

    # ------------------------------------------------------- a slow start

    def times(self, seconds, before):
        """A good start now, that took so many seconds, after others."""
        self.starts(0)
        self.put("sessions", "1 1000 me seat0 1 user tty1 no -\n")
        self.put("var/log/raye/care/speed", "".join(f"{ms}\n" for ms in before))
        self.put("units.txt", "Id=sddm.service\nInactiveExitTimestampMonotonic=2000000\n"
                 f"ActiveEnterTimestampMonotonic={seconds}000000\n")
        os.utime(self.root / "var/lib/dpkg/status", (GOOD - 50,) * 2)
        self.program("systemctl", 'case "$*" in *Userspace*) echo 1000 ;; *display-manager*) echo sddm.service ;; *" *"*) cat "$ROOT/units.txt" ;; esac')
        self.look("started")

    def speed(self):
        return [int(line[0]) for line in self.lines("var/log/raye/care/speed")]

    def slow_said(self):
        return [line[0] for line in self.lines("run/raye/care/started")]

    def test_one_slow_start_is_only_written_down(self):
        self.times(80, [10_000] * 6)
        self.assertEqual((self.speed()[-1], self.history(), self.slow_said()), (79_999, [], []))

    def test_two_slow_starts_in_a_row_are_said(self):
        self.times(80, [10_000] * 6 + [80_000])
        self.assertEqual((self.history(), self.slow_said()), ([("RAYE-START-03", "failed")], ["RAYE-START-03"]))

    def test_a_lost_swap_drive_is_not_waited_for_any_more(self):
        self.put("etc/fstab", "# mine\nUUID=1 / btrfs defaults 0 0\nUUID=gone none swap sw 0 0\n/swapfile none swap sw 0 0\n")
        (self.root / "etc/fstab").chmod(0o644)
        self.times(100, [10_000] * 6 + [100_000])
        self.assertEqual((self.root / "etc/fstab").read_text(),
                         "# mine\nUUID=1 / btrfs defaults 0 0\nUUID=gone none swap sw,nofail,x-systemd.device-timeout=10s 0 0\n/swapfile none swap sw 0 0\n")
        self.assertEqual((self.root / "etc/fstab").stat().st_mode & 0o777, 0o644)
        self.assertEqual((self.history(), self.slow_said()), ([("RAYE-START-03", "repaired")], []))

    def test_nofail_alone_still_waits_and_a_time_set_by_the_person_stays(self):
        mine = "UUID=lost2 none swap sw,x-systemd.device-timeout=40s 0 0\n"
        self.put("etc/fstab", "UUID=gone none swap sw,nofail 0 0\n" + mine)
        self.times(100, [10_000] * 6 + [100_000])
        self.assertEqual((self.root / "etc/fstab").read_text(),
                         "UUID=gone none swap sw,nofail,x-systemd.device-timeout=10s 0 0\n" + mine)

    def test_a_swap_drive_that_is_there_stays_as_it_is(self):
        self.put("etc/fstab", "UUID=1 / btrfs defaults 0 0\nUUID=here none swap sw 0 0\n")
        self.put("dev/disk/by-uuid/here", "")
        self.times(100, [10_000] * 6 + [100_000])
        self.assertIn("UUID=here none swap sw 0 0\n", (self.root / "etc/fstab").read_text())

    def test_the_start_after_new_packages_does_not_count(self):
        self.times(80, [10_000] * 6 + [80_000])
        history = self.history()
        self.starts(0)
        os.utime(self.root / "var/lib/dpkg/status", (GOOD + 50,) * 2)
        speed = self.speed()
        self.look("started")
        self.assertEqual((self.speed(), self.history()), (speed, history))


for name in dir(Fixture):       # the fixture's own tests run in test_care
    if name.startswith("test_"):
        setattr(Start, name, None)
del Fixture


if __name__ == "__main__":
    unittest.main()
