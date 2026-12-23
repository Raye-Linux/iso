# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-care against a folder that stands for the PC, with its own programs.
A repair program changes the folder as the real one changes a PC, so the
second look says whether the repair worked."""
import os
import pathlib
import subprocess
import tempfile
import time
import unittest

RELEASE = pathlib.Path(__file__).resolve().parents[2]
HELPER = os.environ.get("RAYE_HELPER", str(RELEASE.parent / "helpers/target/release/raye-helper"))

SYSTEMCTL = """
last=; for a in "$@"; do last=$a; done
unit="$ROOT/units/$last"
case " $* " in
*" show "*) [ -e "$unit" ] && cat "$unit" || printf 'LoadState=not-found\\nActiveState=inactive\\nUnitFileState=\\nResult=success\\n'
    [ ! -e "$unit.then" ] || mv "$unit.then" "$unit" ;;
*" restart "*|*" start "*) [ -e "$ROOT/broken" ] && exit 1
    printf 'LoadState=loaded\\nActiveState=active\\nUnitFileState=enabled\\nResult=success\\n' > "$unit" ;;
esac
"""


class Care(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        for folder in ("bin", "units", "etc", "proc/1", "boot", "run/systemd/resolve", "var/lib/dpkg/updates"):
            (self.root / folder).mkdir(parents=True)
        self.put("proc/1/mounts", "/dev/sda2 / btrfs rw,noatime 0 0\n/dev/sda2 /home btrfs rw 0 0\n")
        self.put("proc/cmdline", "root=UUID=1 ro quiet\n")
        self.put("etc/fstab", "UUID=1 / btrfs defaults 0 0\nUUID=1 /home btrfs subvol=@home 0 0\n")
        self.put("run/systemd/resolve/stub-resolv.conf", "nameserver 127.0.0.53\n")
        (self.root / "etc/resolv.conf").symlink_to("../run/systemd/resolve/stub-resolv.conf")
        self.put("space", f"/ {90 << 30} {100 << 30}\n/boot 1 1\n")
        self.program("systemctl", SYSTEMCTL)
        self.program("snapper", "")
        self.program("dpkg-query", 'cat "$ROOT/packages"')
        self.put("packages", "ii \nrc \n")
        self.put("units/raye-cleanup.timer", "ActiveState=active\nUnitFileState=enabled\n")
        self.program("lpstat", "")
        self.program("systemd-run", "")
        self.put("units/graphical-session.target", "ActiveState=active\nUnitFileState=static\n")
        for name in ("NetworkManager", "systemd-resolved", "systemd-timesyncd"):
            self.unit(name)
        # as on Raye: the socket starts it when something prints
        self.unit("cups", enabled="disabled")
        self.put("units/cups.socket", "ActiveState=active\nUnitFileState=enabled\n")

    def put(self, name, text):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def program(self, name, body):
        file = self.root / "bin" / name
        file.write_text(f'#!/bin/sh\nROOT={self.root}\necho "{name} $*" >> "$ROOT/calls"\n{body}\n')
        file.chmod(0o755)

    def unit(self, name, active="active", enabled="enabled", result="success"):
        self.put(f"units/{name}.service",
                 f"LoadState=loaded\nActiveState={active}\nUnitFileState={enabled}\nResult={result}\n")

    def calls(self, name):
        file = self.root / "calls"
        return [c for c in file.read_text().splitlines() if c.startswith(name + " ")] if file.exists() else []

    def look(self, word="look"):
        done = subprocess.run([HELPER, "raye-care", "--test-root", str(self.root), word],
                              capture_output=True, text=True, timeout=30, env={"PATH": "/usr/bin:/bin"})
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def lines(self, name):
        file = self.root / name
        return [tuple(line.split("\t")) for line in file.read_text().splitlines()] if file.exists() else []

    def history(self):
        return [(code, end) for _, code, end in self.lines("var/log/raye/care/history")]

    def open(self):
        return [(line[0], line[1]) for line in self.lines("run/raye/care/open")]

    def repaired(self, code):
        self.assertEqual(self.history(), [(code, "repaired")])
        self.assertEqual(self.open(), [])

    # ---------------------------------------------------------- every check

    def test_a_healthy_pc_is_left_alone(self):
        self.look()
        self.assertEqual((self.history(), self.open()), ([], []))
        self.assertEqual([c for c in self.calls("systemctl") if " show " not in c], [])
        self.assertEqual(self.calls("snapper"), [])

    def test_at_most_two_tries_then_it_says_so_and_stays_quiet(self):
        self.unit("NetworkManager", "failed", result="exit-code")
        self.put("broken", "")
        self.look()
        self.assertEqual(self.open(), [("RAYE-NET-02", "failed")])
        starts = [c for c in self.calls("systemctl") if " restart " in c]
        self.assertEqual(len(starts), 2)
        self.look()
        self.assertEqual([c for c in self.calls("systemctl") if " restart " in c], starts)
        self.assertEqual(self.open(), [("RAYE-NET-02", "failed")])
        self.assertEqual(self.history(), [("RAYE-NET-02", "failed")])

    def test_the_tries_come_back_after_a_day(self):
        self.unit("NetworkManager", "failed", result="exit-code")
        old = int(time.time()) - 25 * 3600
        self.put("var/log/raye/care/tries", f"RAYE-NET-02\t{old}\nRAYE-NET-02\t{old}\n")
        self.look()
        self.repaired("RAYE-NET-02")

    def test_a_wrong_clock_does_not_give_more_tries(self):
        self.unit("NetworkManager", "failed", result="exit-code")
        self.put("broken", "")
        # the clock went back to before this Raye was made; the tries are from yesterday's good clock
        self.put("usr/lib/os-release", "")
        os.utime(self.root / "usr/lib/os-release", (time.time() + 9e6,) * 2)
        later = int(time.time() + 9.1e6)
        self.put("var/log/raye/care/tries", f"RAYE-NET-02\t{later}\nRAYE-NET-02\t{later}\n")
        self.look()
        self.assertEqual([c for c in self.calls("systemctl") if "restart NetworkManager" in c], [])

    def test_a_problem_that_goes_away_closes(self):
        self.unit("NetworkManager", "failed", result="exit-code")
        self.put("broken", "")
        self.look()
        self.unit("NetworkManager")
        self.look()
        self.assertEqual(self.open(), [])

    def test_a_problem_seen_once_only_is_no_problem(self):
        self.program("systemctl", SYSTEMCTL.replace("*\" show \"*)", """*" show "*NetworkManager*)
            if [ -e "$ROOT/seen" ]; then cat "$unit"; else touch "$ROOT/seen"
            printf 'LoadState=loaded\\nActiveState=failed\\nUnitFileState=enabled\\nResult=exit-code\\n'; fi ;;
        *" show "*)"""))
        self.look()
        self.assertEqual((self.history(), self.open()), ([], []))

    def test_the_live_session_is_left_alone(self):
        self.put("proc/cmdline", "boot=casper quiet\n")
        self.unit("NetworkManager", "failed", result="exit-code")
        self.look()
        self.assertEqual(self.history(), [])

    # ------------------------------------------------- an update that hangs

    def hang(self, polls):
        """raye-update > apt-get > dpkg > foo.postinst > systemctl, which waits."""
        self.put("group", "/system.slice/raye-update.service\n")
        self.put("state", "running\n")
        self.program("systemctl", 'case "$*" in *SystemState*) cat "$ROOT/state" ;; *ControlGroup*) n=$(cat "$ROOT/polls"); [ "$n" -gt 0 ] || exit 0; '
                                  'echo $((n-1)) > "$ROOT/polls"; cat "$ROOT/group" ;; esac')
        self.put("polls", str(polls))
        self.put("sys/fs/cgroup/system.slice/raye-update.service/cgroup.procs", "10\n11\n12\n13\n14\n")
        for pid, parent, name in ((10, 1, "raye-update"), (11, 10, "apt-get"), (12, 11, "dpkg"),
                                  (13, 12, "foo.postinst (x)"), (14, 13, "systemctl")):
            self.put(f"proc/{pid}/stat", f"{pid} ({name}) S {parent} " + "0 " * 9 + "1 2 " + "0 " * 6 + f"{pid}00 0\n")
            self.put(f"proc/{pid}/io", "rchar: 5\nwchar: 6\n")
        self.program("kill", 'rm -r "$ROOT/proc/$2"; echo 10 > "$ROOT/sys/fs/cgroup/system.slice/raye-update.service/cgroup.procs"')

    def watch(self):
        done = subprocess.run([HELPER, "raye-care", "--test-root", str(self.root), "watch-update", "raye-update.service"],
                              capture_output=True, text=True, timeout=30, env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(done.returncode, 0)

    def test_an_update_that_hangs_is_freed_by_ending_what_dpkg_waits_for(self):
        self.hang(polls=25)
        self.watch()
        self.assertEqual(self.calls("kill"), ["kill -TERM 14"])
        self.assertEqual(self.history(), [("RAYE-UPD-04", "repaired")])
        self.assertIn("systemctl start --no-block raye-care.service", self.calls("systemctl"))

    def test_a_shutdown_does_not_wait_for_a_program_that_hangs(self):
        self.hang(polls=6)
        self.put("state", "stopping\n")
        self.program("plymouth", "")
        self.watch()
        self.assertEqual(self.calls("kill"), ["kill -TERM 14"])
        self.assertIn("plymouth display-message --text=raye:finishing-updates", self.calls("plymouth"))
        # nothing new is started on the way down
        self.assertEqual([c for c in self.calls("systemctl") if " start " in c], [])

    def test_the_watcher_lives_on_during_a_shutdown(self):
        unit = (pathlib.Path(__file__).parents[1] / "system/raye-care-watch@.service").read_text()
        self.assertIn("\nDefaultDependencies=no\n", unit)
        # the slice systemd makes for a unit with an @ is stopped first
        self.assertIn("\nSlice=system.slice\n", unit)

    def test_a_shutdown_leaves_a_program_that_works_alone(self):
        self.hang(polls=3)
        self.put("state", "stopping\n")
        self.program("plymouth", "")
        self.watch()
        self.assertEqual(self.calls("kill"), [])

    def test_a_repair_holds_a_shutdown_for_75_seconds_at_most(self):
        self.put("packages", "iF \n")
        self.look()
        self.assertIn("--property=TimeoutStopSec=75s", self.calls("systemd-run")[0])

    def test_the_repair_of_an_update_is_watched_too(self):
        self.put("packages", "iF \n")
        self.look()
        self.assertTrue(self.calls("systemd-run"))
        for call in self.calls("systemd-run"):
            self.assertIn("--property=Wants=raye-care-watch@raye-care-packages.service", call)

    def test_an_update_that_ends_in_time_is_left_alone(self):
        self.hang(polls=12)
        self.watch()
        self.assertEqual((self.calls("kill"), self.history()), ([], []))

    def test_an_update_that_nothing_frees_is_said(self):
        self.hang(polls=400)
        self.program("kill", "")
        self.watch()
        self.assertEqual(len(self.calls("kill")), 8)
        self.assertEqual((self.history(), self.open()), ([("RAYE-UPD-04", "failed")], [("RAYE-UPD-04", "failed")]))

    # -------------------------------------------------------------- network

    def test_a_unit_that_still_tries_by_itself_is_waited_for(self):
        self.unit("NetworkManager", "failed", result="exit-code")
        (self.root / "units/NetworkManager.service").rename(self.root / "units/NetworkManager.service.then")
        self.unit("NetworkManager", "activating")
        self.look()
        self.repaired("RAYE-NET-02")

    def test_a_unit_that_starts_for_long_is_left_alone(self):
        self.unit("NetworkManager", "activating")
        self.look()
        self.assertEqual((self.history(), self.open()), ([], []))

    def test_net_02_a_failed_network_service_starts_again(self):
        self.unit("NetworkManager", "failed", result="exit-code")
        self.look()
        self.repaired("RAYE-NET-02")

    def test_net_02_stopped_or_turned_off_on_purpose_stays(self):
        for state in (("inactive", "enabled"), ("failed", "disabled"), ("failed", "masked")):
            self.unit("NetworkManager", *state)
            self.look()
            self.assertEqual((self.history(), self.open()), ([], []), state)

    def test_net_01_the_name_service_starts_again(self):
        self.unit("systemd-resolved", "failed", result="signal")
        self.look()
        self.repaired("RAYE-NET-01")

    def test_net_01_a_missing_or_broken_link_is_put_back(self):
        link = self.root / "etc/resolv.conf"
        for break_it in (link.unlink, lambda: (link.unlink(), link.symlink_to("/nowhere/resolv.conf"))):
            break_it()
            self.look()
            self.assertEqual(os.readlink(link), "../run/systemd/resolve/stub-resolv.conf")
        self.assertEqual(self.history(), [("RAYE-NET-01", "repaired")] * 2)

    def test_net_01_an_empty_file_is_kept_beside_the_link(self):
        link = self.root / "etc/resolv.conf"
        link.unlink()
        link.write_text("\n# nothing\n")
        self.look()
        self.repaired("RAYE-NET-01")
        self.assertEqual((self.root / "etc/resolv.conf.before-raye-care").read_text(), "\n# nothing\n")

    def test_net_01_the_first_file_kept_is_never_lost(self):
        link = self.root / "etc/resolv.conf"
        self.put("etc/resolv.conf.before-raye-care", "# nameserver 10.0.0.1\n")
        link.unlink()
        link.write_text("# second\n")
        self.look()
        kept = sorted(f.read_text() for f in (self.root / "etc").glob("resolv.conf.before-raye-care*"))
        self.assertEqual(kept, ["# nameserver 10.0.0.1\n", "# second\n"])

    def test_net_01_only_a_changed_file_needs_a_restore_point(self):
        self.put("etc/snapper/configs/root", "")
        self.unit("systemd-resolved", "failed", result="signal")
        self.look()
        self.assertEqual(self.calls("snapper"), [])
        (self.root / "etc/resolv.conf").unlink()
        self.look()
        self.assertEqual(len(self.calls("snapper")), 1)

    def test_net_01_a_file_the_person_wrote_stays(self):
        link = self.root / "etc/resolv.conf"
        link.unlink()
        link.write_text("nameserver 192.168.1.5\n")
        self.look()
        self.assertEqual(link.read_text(), "nameserver 192.168.1.5\n")
        self.assertEqual(self.history(), [])

    # ----------------------------------------------------------------- disk

    def test_disk_01_cleans_early_and_says_nothing(self):
        self.put("space", f"/ {5 << 29} {100 << 30}\n/boot 1 1\n")
        self.look()
        self.assertEqual([c for c in self.calls("systemctl") if "raye-cleanup" in c and " start " in c],
                         ["systemctl start raye-cleanup.service"])
        self.assertEqual(self.open(), [])
        self.look()
        self.assertEqual(len([c for c in self.calls("systemctl") if "raye-cleanup" in c and " start " in c]), 1)

    def test_disk_01_a_big_disk_with_room_and_a_clean_up_turned_off_stay(self):
        self.put("space", f"/ {130 << 30} {2000 << 30}\n/boot 1 1\n")
        self.look()
        self.put("space", f"/ {5 << 29} {100 << 30}\n/boot 1 1\n")
        self.put("units/raye-cleanup.timer", "ActiveState=inactive\nUnitFileState=disabled\n")
        self.look()
        self.assertEqual([c for c in self.calls("systemctl") if " start " in c], [])

    def test_disk_02_a_read_only_disk_is_said_and_never_written_to(self):
        self.put("proc/1/mounts", "/dev/sda2 / btrfs ro,noatime 0 0\n")
        self.look()
        self.assertEqual(self.open(), [("RAYE-DISK-02", "failed")])
        self.assertEqual([c for c in self.calls("systemctl") if " show " not in c], [])

    def test_disk_02_read_only_as_the_person_set_it_is_fine(self):
        self.put("proc/1/mounts", "/dev/sda2 / btrfs ro,noatime 0 0\n")
        self.put("etc/fstab", "UUID=1 / btrfs noatime,ro 0 0\n")
        self.look()
        self.assertEqual(self.open(), [])

    # ----------------------------------------------------------------- boot

    def full_boot(self):
        self.put("proc/1/mounts", "/dev/sda2 / btrfs rw 0 0\n/dev/sda1 /boot ext4 rw 0 0\n")
        self.put("boot/vmlinuz-7", "k" * 1000)
        self.put("boot/initrd.img-7", "i" * 4000)
        self.put("space", f"/ {90 << 30} {100 << 30}\n/boot 4000 100000\n")

    def test_boot_01_old_kernels_make_room(self):
        self.full_boot()
        self.program("systemd-run", f'printf "/ {90 << 30} {100 << 30}\\n/boot 50000 100000\\n" > "$ROOT/space"')
        self.look()
        self.repaired("RAYE-BOOT-01")
        self.assertIn("raye-kernel-clean --before-install", self.calls("systemd-run")[0])

    def test_boot_01_no_room_to_make_is_said(self):
        self.full_boot()
        self.program("systemd-run", "")
        self.look()
        self.assertEqual(self.open(), [("RAYE-BOOT-01", "failed")])

    def test_boot_01_waits_while_something_installs(self):
        self.full_boot()
        (self.root / "system-update").symlink_to("/var/lib/raye-update")
        self.look()
        self.assertEqual((self.calls("systemd-run"), self.open()), ([], []))

    def test_boot_01_makes_a_restore_point_first(self):
        self.full_boot()
        self.put("etc/snapper/configs/root", "")
        self.look()
        self.assertEqual(len(self.calls("snapper")), 1)

    # ------------------------------------------------------------- packages

    def broken_packages(self):
        self.put("var/lib/dpkg/updates/0001", "Package: x\n")
        self.program("systemd-run", 'rm -f "$ROOT"/var/lib/dpkg/updates/*')

    def test_upd_01_repairs_after_a_restore_point(self):
        self.broken_packages()
        self.put("etc/snapper/configs/root", "")
        self.look()
        self.repaired("RAYE-UPD-01")
        order = [c.split()[0] for c in (self.root / "calls").read_text().splitlines()
                 if c.startswith(("snapper", "systemd-run"))]
        self.assertEqual(order, ["snapper", "systemd-run"])
        self.assertIn("/usr/libexec/raye-update-rs repair", self.calls("systemd-run")[0])
        # a shutdown waits for the install instead of cutting it
        self.assertIn("KillSignal=SIGCONT", self.calls("systemd-run")[0])

    def test_upd_01_sees_a_package_that_stopped_half_way(self):
        for state, problem in (("iU ", True), ("iF ", True), ("iHR", True), ("it ", True), ("hi ", False), ("un ", False)):
            self.put("packages", f"ii \n{state}\n")
            self.program("systemd-run", 'echo "ii " > "$ROOT/packages"')
            (self.root / "var/log/raye/care/history").unlink(missing_ok=True)
            (self.root / "var/log/raye/care/tries").unlink(missing_ok=True)
            self.look()
            self.assertEqual(self.history(), [("RAYE-UPD-01", "repaired")] if problem else [], state)

    def test_upd_01_no_restore_point_no_repair(self):
        self.broken_packages()
        self.put("etc/snapper/configs/root", "")
        self.program("snapper", "exit 1")
        self.look()
        self.assertEqual(self.calls("systemd-run"), [])
        self.assertEqual(self.open(), [("RAYE-UPD-01", "failed")])

    def test_upd_01_an_install_that_runs_is_no_problem(self):
        self.broken_packages()
        lock = self.root / "var/lib/dpkg/lock-frontend"
        import fcntl
        with open(lock, "w") as held:
            fcntl.lockf(held, fcntl.LOCK_EX)
            self.look()
        self.assertEqual((self.history(), self.open()), ([], []))

    def test_upd_01_a_prepared_update_is_left_to_the_next_start(self):
        self.broken_packages()
        (self.root / "system-update").symlink_to("/var/lib/raye-update")
        self.look()
        self.assertEqual(self.history(), [])

    # ---------------------------------------------------------------- clock

    def test_time_01_the_time_service_starts_again(self):
        self.unit("systemd-timesyncd", "failed", result="exit-code")
        self.look()
        self.repaired("RAYE-TIME-01")

    def test_time_01_the_clock_set_by_hand_stays(self):
        self.unit("systemd-timesyncd", "failed", "disabled", result="exit-code")
        self.look()
        self.assertEqual(self.history(), [])

    def test_time_01_a_day_before_this_raye_was_made_is_wrong(self):
        self.put("usr/lib/os-release", "")
        os.utime(self.root / "usr/lib/os-release", (time.time() + 9e6,) * 2)
        self.look()
        self.assertEqual(self.open(), [("RAYE-TIME-01", "failed")])

    # -------------------------------------------------------------- printer

    def printer(self, why):
        self.put("queue", f"printer Office disabled since Wed 23 Dec 2026 -\n\t{why}\n")
        self.program("lpstat", 'cat "$ROOT/queue"')
        self.program("cupsenable", 'echo "printer Office is idle.  enabled since now" > "$ROOT/queue"')

    def test_prn_01_a_stuck_queue_starts_again(self):
        self.printer("Printer stopped due to backend errors; please consult the error_log file for details.")
        self.look()
        self.repaired("RAYE-PRN-01")
        self.assertEqual(self.calls("cupsenable"), ["cupsenable Office"])

    def test_prn_01_the_print_service_starts_again_unless_printing_is_off(self):
        self.unit("cups", "failed", "disabled", result="core-dump")
        self.put("units/cups.socket", "ActiveState=inactive\nUnitFileState=disabled\n")
        self.look()
        self.assertEqual(self.history(), [])
        self.put("units/cups.socket", "ActiveState=active\nUnitFileState=enabled\n")
        self.look()
        self.repaired("RAYE-PRN-01")

    def test_prn_01_a_printer_paused_by_the_person_stays_paused(self):
        for why in ("Paused", "do not use, wrong toner", "reason unknown"):
            self.printer(why)
            self.look()
        self.assertEqual((self.calls("cupsenable"), self.history()), ([], []))

    # -------------------------------------------------------------- session

    def test_the_session_brings_sound_and_the_taskbar_back(self):
        self.unit("wireplumber", "failed", result="exit-code")
        self.unit("plasma-plasmashell", "failed", result="core-dump")
        self.look("look-session")
        history = [(code, end) for _, code, end in self.lines("home/.local/state/raye/care/history")]
        self.assertEqual(sorted(history), [("RAYE-DESK-01", "repaired"), ("RAYE-SND-01", "repaired")])
        self.assertTrue(all(" --user " in c for c in self.calls("systemctl")))

    def test_the_taskbar_stays_down_at_sign_out(self):
        self.unit("plasma-plasmashell", "failed", result="core-dump")
        self.put("units/graphical-session.target", "ActiveState=inactive\nUnitFileState=static\n")
        self.look("look-session")
        self.assertEqual([c for c in self.calls("systemctl") if " restart " in c], [])

    def tell(self, lang="en_US.UTF-8"):
        (self.root / "calls").unlink(missing_ok=True)
        subprocess.run([HELPER, "raye-care", "--test-root", str(self.root), "tell"], check=True, timeout=30,
                       env={"PATH": "/usr/bin:/bin", "LANG": lang})
        return self.calls("systemd-run")

    def test_a_message_is_shown_once_a_day(self):
        self.put("run/raye/care/open", "RAYE-NET-01\tfailed\n")
        self.assertEqual(len(self.tell()), 1)
        self.assertEqual(self.tell(), [])
        old = int(time.time()) - 25 * 3600
        self.put("home/.local/state/raye/care/told", f"RAYE-NET-01\t{old}\n")
        self.assertEqual(len(self.tell()), 1)

    def test_a_message_shows_when_the_home_cannot_be_written(self):
        self.put("run/raye/care/open", "RAYE-DISK-02\tfailed\n")
        self.put("home/.local/state/raye", "a file in the way stands for a read-only disk")
        self.assertEqual(len(self.tell()), 1)
        self.assertEqual(self.tell(), [])

    def test_a_code_nobody_knows_is_never_shown(self):
        self.put("run/raye/care/open", "RAYE-$(id)\tfailed\n../x\tfailed\n\n")
        self.assertEqual(self.tell(), [])

    def test_the_words_carry_no_jargon_and_end_with_the_code(self):
        text = subprocess.run([HELPER, "raye-care", "words"], check=True, capture_output=True, text=True).stdout
        rows = [line.split("\t") for line in text.splitlines()]
        self.assertGreaterEqual(len(rows), 18)
        for code, lang, title, body, button in rows:
            self.assertTrue(title and body and button, (code, lang))
            for word in ("service", "DNS", "/boot", "dpkg", "daemon", "partition", "sudo", "systemd", "kernel"):
                self.assertNotIn(word.lower(), (title + " " + body).lower(), (code, lang))
            # a notice has three lines, the last one is the code; DESK-01 is a window
            if code != "RAYE-DESK-01":
                self.assertLessEqual(len(body.replace("{when}", "22/12/2026 23:55")), 100, (code, lang))
        self.assertEqual({r[0] for r in rows if r[1] == "en"}, {r[0] for r in rows if r[1] == "fr"})


if __name__ == "__main__":
    unittest.main()
