"""Two kernels stay: the one in use and one to start in its place. dpkg, apt
and the start menu are played here."""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parents[1]
K8, K9, K10, K11 = ("7.3.%s-r1-raye" % n for n in (8, 9, 10, 11))
OLD = "7.0.14-44r5-raye"
U42, U43, U44 = ("7.0.0-%s-generic" % n for n in (42, 43, 44))
ENTRY = "gnulinux-advanced-1>gnulinux-%s-advanced-1"


def load():
    loader = importlib.machinery.SourceFileLoader("raye_kernel_clean", str(HERE / "raye-kernel-clean"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        for d in ("boot/grub", "lib/modules", "var/lib/raye-kernel", "run/raye", "run/user/1000", "etc/default", "var/log/apt"):
            (self.root / d).mkdir(parents=True)
        self.mod = load()
        self.mod.ROOT = str(self.root)
        self.mod.run = self.run_command
        self.running, self.packages, self.depends = K11, {}, {}
        self.drags, self.calls, self.purge_ok, self.grubenv = {}, [], True, ""
        self.wants = {}
        self.mod.LOCK_WAIT = 0

    # ------------------------------------------------ the played computer
    def kernel(self, rel, *extra, state="ii"):
        names = ["linux-image-" + rel, *extra]
        if rel.endswith("-raye"):
            names.append("linux-headers-" + rel)
        else:
            names += ["linux-modules-" + rel, "linux-headers-" + rel,
                      "linux-headers-" + rel.removesuffix("-generic")]
        for n in names:
            self.packages[n] = state
        for part in ("vmlinuz", "initrd.img", "config", "System.map"):
            (self.root / "boot" / f"{part}-{rel}").write_text("x")
        (self.root / "lib/modules" / rel).mkdir()
        with open(self.root / "boot/grub/grub.cfg", "a") as f:
            f.write("menuentry_id_option 'gnulinux-%s-advanced-1'\n" % rel)

    def ubuntu(self, rel):
        """What Ubuntu's own kernel comes with: packages that follow it."""
        self.kernel(rel)
        for name, needs in (("linux-generic-hwe-26.04", "linux-image-generic-hwe-26.04 (= 1), linux-headers-generic-hwe-26.04 (= 1)"),
                            ("linux-image-generic-hwe-26.04", "linux-image-%s (= 1), linux-firmware" % rel),
                            ("linux-headers-generic-hwe-26.04", "linux-headers-%s (= 1)" % rel)):
            self.packages[name], self.depends[name] = "ii", needs
        self.packages["linux-firmware"] = "ii"

    def follow(self, rel, meta="linux-image-raye"):
        self.packages[meta] = "ii"
        self.depends[meta] = f"linux-image-{rel} (= 1)"

    def run_command(self, cmd, timeout=None):
        self.calls.append(cmd)
        if cmd[0] == "uname":
            return 0, self.running + "\n"
        if cmd[0] == "dpkg-query":
            return 0, "".join("%s\t%s \t%s\n" % (n, s, self.depends.get(n, ""))
                              for n, s in self.packages.items())
        if cmd[0] == "dpkg":
            key = lambda v: [int(x) for x in re.findall(r"\d+", v)]
            return (0 if key(cmd[2]) > key(cmd[4]) else 1), ""
        if cmd[0] == "grub-editenv":
            return 0, self.grubenv
        if cmd[0] == "flock":
            self.grubenv = re.sub(r"(?m)^saved_entry=.*$", "saved_entry=" + cmd[-1], self.grubenv)
            return 0, ""
        if cmd[0] in ("apt-mark", "update-grub", self.mod.TPM):
            return 0, ""
        names = cmd[cmd.index("purge") + 1:]
        gone = set(names) | {d for n in names for d in self.drags.get(n, ())}
        if "-s" in cmd:
            return 0, "".join("Purg %s [1]\n" % n for n in sorted(gone)) + \
                "".join("Inst %s (1)\n" % w for n in names for w in self.wants.get(n, ()))
        if self.purge_ok:
            for n in gone:
                self.packages.pop(n, None)
        return (0 if self.purge_ok else 100), ""

    def started(self, *rels):
        (self.root / "var/lib/raye-kernel/started").write_text("".join(r + "\n" for r in rels))

    def history(self, command, install, person=True):
        with open(self.root / "var/log/apt/history.log", "a") as f:
            f.write("\nStart-Date: 2026-12-01  10:00:00\nCommandline: %s\n%sInstall: %s\nEnd-Date: x\n"
                    % (command, "Requested-By: sam (1000)\n" if person else "", install))

    def left(self):
        return sorted(n.removeprefix("linux-image-") for n in self.packages if re.match(r"linux-image-\d", n))

    def purges(self):
        return [c for c in self.calls if "purge" in c and "-s" not in c]

    # ------------------------------------------------------------ the rule
    def test_the_running_one_and_the_last_good_one_stay(self):
        for rel in (OLD, K8, K9, K10, K11):
            self.kernel(rel, "linux-modules-nvidia-595-open-" + rel, "linux-modules-broadcom-sta-" + rel)
        self.follow(K11)
        self.started(K10, K9)
        self.assertEqual(self.mod.main(["run"]), 0)
        self.assertEqual(self.left(), [K10, K11])
        for rel in (OLD, K8, K9):
            self.assertFalse([n for n in self.packages if n.endswith(rel)])
            self.assertFalse(list((self.root / "boot").glob("*-" + rel)))
            self.assertFalse((self.root / "lib/modules" / rel).exists())
        self.assertTrue((self.root / "boot" / ("vmlinuz-" + K10)).exists())
        self.assertIn("linux-modules-nvidia-595-open-" + K10, self.packages)

    def test_a_newer_one_that_never_started_well_does_not_count_as_good(self):
        for rel in (K8, K9, K10, K11):
            self.kernel(rel)
        self.follow(K11)
        self.started(K8)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K8, K11]))

    def test_only_the_word_run_removes(self):
        self.four()
        before = (self.root / "var/lib/raye-kernel/started").read_text()
        for argv in ([], ["--help"], ["-h"], ["--dry-run"], ["run", "--help"], ["--before-install", "x"]):
            with self.subTest(argv):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(self.mod.main(argv), 2)
                self.assertIn("raye-kernel-clean run", err.getvalue())
                self.assertEqual(self.calls, [])
        self.assertEqual((self.root / "var/lib/raye-kernel/started").read_text(), before)

    def test_what_an_earlier_removal_left_behind_goes(self):
        for rel in (K10, K11):
            self.kernel(rel)
        self.kernel(K8, state="rc")
        self.follow(K11)
        self.started(K10)
        self.mod.main(["run"])
        self.assertNotIn("linux-image-" + K8, self.packages)
        self.assertFalse((self.root / "boot" / ("initrd.img-" + K8)).exists())

    # ---------------------------------------------------- which two stay
    def test_the_owners_pc_goes_from_four_to_two(self):
        # Dev channel: the one in use, the last good one, a 7.0 one and Ubuntu's
        self.ubuntu(U43)
        for rel in (OLD, K8, K9):
            self.kernel(rel)
        self.running = K9
        self.follow(K9)
        self.started(K9, K8, OLD, U43)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K8, K9]))
        self.assertFalse([n for n in self.packages if "generic" in n or U43[:-8] in n])
        self.assertIn("linux-image-raye", self.packages)
        self.assertIn("linux-firmware", self.packages)

    def test_before_the_restart_the_newest_is_the_second(self):
        self.ubuntu(U43)
        for rel in (K8, K9, K10, K11):
            self.kernel(rel)
        self.running = K10
        self.follow(K11)
        self.started(K10, K9, U43)
        for mode in ("--after-install", "run"):
            self.mod.main([mode])
            self.assertEqual(self.left(), sorted([K10, K11]))

    def test_after_the_restart_the_last_good_one_is_the_second(self):
        for rel in (K9, K10, K11):
            self.kernel(rel)
        self.follow(K11)
        self.started(K10, K9)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K10, K11]))

    def test_the_only_one_known_to_start_stays_until_the_running_one_did(self):
        for rel in (K8, K9, K10, K11):
            self.kernel(rel)
        self.running = K10          # started into the install, no desktop yet
        self.follow(K11)
        self.started(K9, K8)
        self.mod.main(["--after-install"])
        self.assertEqual(self.left(), sorted([K9, K10, K11]))
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K10, K11]))

    def test_without_a_second_known_to_start_nothing_goes(self):
        self.ubuntu(U43)
        for rel in (OLD, K9, K10):
            self.kernel(rel)
        self.running = K10
        self.follow(K10)
        self.mod.main(["run"])
        self.assertEqual(self.purges(), [])
        self.assertEqual(self.left(), sorted([U43, OLD, K9, K10]))

    def test_no_good_start_at_all_removes_nothing(self):
        self.four()
        self.started()
        self.mod.main(["--before-install"])
        self.assertEqual(self.purges(), [])

    def test_ubuntus_kernel_does_not_come_back_as_a_third(self):
        # its packages were still there and brought a newer one
        self.ubuntu("7.4.0-3-generic")
        for rel in (K10, K11):
            self.kernel(rel)
        self.follow(K11)
        self.started(K11, K10)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K10, K11]))
        self.assertNotIn("linux-generic-hwe-26.04", self.packages)

    def test_a_pc_on_ubuntus_kernel_keeps_ubuntus_two(self):
        for mark in ("failed", "ready"):
            with self.subTest(mark):
                self.packages.clear()
                for d in (self.root / "lib/modules").iterdir():
                    d.rmdir()
                self.kernel(U42)
                self.kernel(U43)
                self.ubuntu(U44)
                self.kernel(K11)
                self.follow(K11)
                self.running = U43
                (self.root / "var/lib/raye-kernel" / mark).write_text("")
                self.mod.main(["run"])
                self.assertEqual(self.left(), sorted([U43, U44]))
                self.assertIn("linux-generic-hwe-26.04", self.packages)
                # Raye's is put in again when its key is
                self.assertFalse((self.root / "var/lib/raye-kernel/ready").exists())
                (self.root / "var/lib/raye-kernel" / mark).unlink(missing_ok=True)

    def test_on_ubuntus_kernel_for_a_day_raye_still_updates(self):
        self.ubuntu(U43)
        for rel in (K10, K11):
            self.kernel(rel)
        self.follow(K11)
        self.running = U43
        self.started(K10, K11)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([U43, K11]))
        self.assertIn("linux-image-raye", self.packages)

    def test_what_new_raye_kernels_come_with_never_goes(self):
        # one put in by hand, newer than the one Raye follows
        for rel in (K8, K9, K10):
            self.kernel(rel)
        self.follow(K9)
        self.running = K10
        self.started(K10, K8, K9)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K9, K10]))
        self.assertIn("linux-image-raye", self.packages)

    def test_a_v3_kernel_just_installed_is_the_second(self):
        v3 = K10.replace("-raye", "v3-raye")
        for rel in (K9, K10, v3):
            self.kernel(rel)
        self.follow(K10)
        self.follow(v3, "raye-kernel-v3")
        self.running = K10
        self.started(K10, K9)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K10, v3]))

    def test_the_kernel_the_next_start_is_for_stays(self):
        self.four()
        self.grubenv = "next_entry=%s\n" % (ENTRY % K8)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K8, K11]))

    # ----------------------------------------------------- the start menu
    def test_the_start_menus_choice_moves_to_the_running_one(self):
        self.four()
        self.grubenv = "raye_gfx_tried=%s\nsaved_entry=%s\n" % (K9, ENTRY % K9)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K10, K11]))
        self.assertIn("saved_entry=%s\n" % (ENTRY % K11), self.grubenv)
        self.assertIn("raye_gfx_tried=" + K9, self.grubenv)

    def test_nothing_goes_when_the_start_menu_does_not_follow(self):
        self.four()
        self.grubenv = "saved_entry=%s\n" % (ENTRY % K9)
        (self.root / "boot/grub/grub.cfg").write_text("")
        self.mod.main(["run"])
        self.assertEqual(self.purges(), [])

    def test_a_choice_of_a_kernel_that_stays_is_left_alone(self):
        self.four()
        self.grubenv = "saved_entry=0\n"
        self.mod.main(["run"])
        self.assertFalse([c for c in self.calls if c[0] == "flock"])

    # ------------------------------------------------------- a person's own
    def test_only_a_hold_keeps_a_third_and_raye_says_so(self):
        self.four()
        self.packages["linux-image-" + K8] = "hi"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K8, K10, K11]))
        self.assertIn("You asked apt to hold %s" % K8, out.getvalue())
        self.assertIn("sudo apt-mark unhold linux-image-" + K8, out.getvalue())

    def test_a_hold_on_what_follows_ubuntus_kernel_counts(self):
        self.four()
        self.ubuntu(U43)
        self.packages["linux-generic-hwe-26.04"] = "hi"
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([U43, K10, K11]))

    def test_show_says_why_and_removes_nothing(self):
        self.four()
        self.packages["linux-image-" + K8] = "hi"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.mod.main(["show"]), 0)
        self.assertEqual(self.purges(), [])
        for line in (K11 + ": in use", K10 + ": to start in its place", K9 + ": goes at the next cleaning", K8 + ": held with apt"):
            self.assertIn(line, out.getvalue())
        self.assertEqual((self.root / "var/lib/raye-kernel/started").read_text().split(), [K10])

    def test_a_kernel_of_ubuntus_a_person_installed_stays_also_later(self):
        self.four()
        self.kernel(U42)
        self.kernel(U43)
        self.history("apt install linux-image-" + U42, "linux-image-%s:amd64 (7.0.0-42.42)" % U42)
        for _ in range(2):
            self.mod.main(["run"])
            self.assertEqual(self.left(), sorted([U42, K10, K11]))
            (self.root / "var/log/apt/history.log").write_text("")

    def test_nothing_goes_when_the_history_cannot_be_read(self):
        self.four()
        (self.root / "var/log/apt/history.log.1.gz").write_text("not gzip")
        self.mod.main(["run"])
        self.assertEqual(self.purges(), [])

    # ----------------------------------------------------------- power cuts
    def test_a_removal_cut_short_is_ended(self):
        for state in ("pH", "pF", "rH", "pU"):
            with self.subTest(state):
                self.packages.clear()
                for d in (self.root / "lib/modules").iterdir():
                    d.rmdir()
                self.four()
                self.packages["linux-image-" + K8] = state
                self.mod.main(["run"])
                self.assertEqual(self.left(), sorted([K10, K11]))

    def test_nothing_goes_when_one_that_stays_has_no_file(self):
        for part in ("vmlinuz", "initrd.img"):
            with self.subTest(part):
                self.packages.clear()
                self.calls.clear()
                for d in (self.root / "lib/modules").iterdir():
                    d.rmdir()
                self.four()
                (self.root / "boot" / f"{part}-{K10}").unlink()
                self.mod.main(["run"])
                self.assertEqual(self.purges(), [])

    def test_an_old_mark_does_not_stop_it_for_weeks(self):
        self.four()
        mark = self.root / "var/lib/raye-kernel/pending"
        mark.write_text("")
        os.utime(mark, (1, 1))
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K10, K11]))

    def test_a_power_cut_in_the_middle_of_dpkgs_work_is_repaired(self):
        # apt refuses everything until dpkg has ended what it began
        self.four()
        mark = self.root / "var/lib/raye-kernel/removing"
        mark.write_text("")
        real, repaired = self.run_command, []

        def run(cmd, timeout=None):
            if cmd[:2] == ["dpkg", "--configure"]:
                repaired.append(cmd)
                return 0, ""
            return real(cmd, timeout) if repaired or cmd[0] != "apt-get" else (100, "")
        self.mod.run = run
        self.assertEqual(self.mod.main(["run"]), 0)
        self.assertEqual(self.left(), sorted([K10, K11]))
        self.assertFalse(mark.exists())
        self.mod.main(["run"])
        self.assertEqual(len(repaired), 1)

    def test_what_is_left_of_a_kernel_that_went_before_the_power_did(self):
        self.four()
        (self.root / "var/lib/raye-kernel/removing").write_text("%s\n%s\n%s\n" % (K8, K9, K10))
        for rel in (K8, K9, K10):
            for n in ("linux-image-", "linux-headers-"):
                del self.packages[n + rel]
        real = self.run_command
        self.mod.run = lambda cmd, timeout=None: (0, "") if cmd[:2] == ["dpkg", "--configure"] else real(cmd, timeout)
        self.assertEqual(self.mod.main(["run"]), 0)
        self.assertEqual([p.name for p in (self.root / "lib/modules").iterdir()], [K11])
        self.assertFalse(list((self.root / "boot").glob("*" + K10)))
        self.assertIn(["update-grub"], self.calls)
        self.assertFalse((self.root / "var/lib/raye-kernel/removing").exists())

    def test_only_its_own_removal_is_repaired(self):
        self.four()
        self.mod.locked = lambda: True
        self.assertEqual(self.mod.main(["run"]), self.mod.LATER)
        self.assertFalse([c for c in self.calls if c[0] == "dpkg" and "--configure" in c])

    def test_nothing_goes_when_the_start_file_of_one_that_stays_is_cut(self):
        self.four()
        check = self.root / self.mod.WHOLE.lstrip("/")
        check.parent.mkdir(parents=True)
        check.touch()
        real = self.run_command
        self.mod.run = lambda cmd, timeout=None: (3 if K10 in cmd[1] else 0, "") if cmd[0] == self.mod.WHOLE else real(cmd, timeout)
        self.mod.main(["run"])
        self.assertEqual(self.purges(), [])

    # -------------------------------------------------------- NVIDIA and TPM
    def test_ubuntus_nvidia_modules_go_with_its_kernel(self):
        self.four()
        self.ubuntu(U43)
        mods = "linux-modules-nvidia-595-open-"
        for name, needs in ((mods + U43, ""), (mods + "generic-hwe-26.04", mods + U43 + " (= 1)"),
                            (mods + K11, ""), (mods + "raye", mods + K11 + " (= 1)")):
            self.packages[name], self.depends[name] = "ii", needs
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K10, K11]))
        self.assertEqual(sorted(n for n in self.packages if n.startswith(mods)), sorted([mods + K11, mods + "raye"]))

    def test_a_kernel_whose_removal_would_install_a_driver_stays(self):
        self.four()
        self.ubuntu(U43)
        self.wants = {"linux-image-" + U43: ["nvidia-dkms-595-open"]}
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([U43, K10, K11]))

    def test_the_tpm_forgets_them_after_the_start_not_in_the_update(self):
        self.four()
        self.started(K11, K10)
        prunes = lambda: [c for c in self.calls if c[0] == self.mod.TPM]
        self.mod.main(["--after-install"])
        self.assertEqual(self.left(), sorted([K10, K11]))
        self.assertEqual(prunes(), [])
        self.mod.main(["run"])
        self.assertEqual(prunes(), [[self.mod.TPM, "prune"]])
        self.mod.main(["run"])
        self.assertEqual(len(prunes()), 1)

    def test_the_lock_is_asked_about_and_never_taken(self):
        lock = self.root / "var/lib/dpkg/lock-frontend"
        lock.parent.mkdir(parents=True)
        lock.touch()
        self.assertFalse(self.mod.locked())
        other = subprocess.Popen([sys.executable, "-c", "import fcntl,sys\nf=open(sys.argv[1],'r+')\nfcntl.lockf(f,fcntl.LOCK_EX)\n"
                                  "print('x',flush=True)\nsys.stdin.read()", str(lock)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(other.stdout.close)
        other.stdout.readline()
        self.assertTrue(self.mod.locked())
        other.communicate(b"")
        self.assertFalse(self.mod.locked())

    def four(self):
        for rel in (K8, K9, K10, K11):
            self.kernel(rel)
        self.follow(K11)
        self.started(K10)

    def test_other_kernels_are_never_looked_at(self):
        self.four()
        for rel in ("7.2.0-custom", "7.1.4-070104-generic-lpae", "6.17.0-1005-oem"):
            self.packages["linux-image-" + rel] = "ii"
        self.packages["linux-image-unsigned-7.2.1-070201-generic"] = "ii"
        self.mod.main(["run"])
        for rel in ("7.2.0-custom", "7.1.4-070104-generic-lpae", "6.17.0-1005-oem"):
            self.assertIn("linux-image-" + rel, self.packages)
        self.assertIn("linux-image-unsigned-7.2.1-070201-generic", self.packages)

    # -------------------------------------------------------------- safety
    def test_a_kernel_that_would_take_something_else_stays(self):
        self.four()
        self.drags = {"linux-image-" + K8: ["nvidia-driver-595-open"]}
        self.mod.main(["run"])
        self.assertIn(K8, self.left())
        self.assertNotIn(K9, self.left())
        self.assertFalse([c for c in self.purges() if "linux-image-" + K8 in c])

    def test_files_stay_when_the_removal_fails(self):
        self.four()
        self.purge_ok = False
        self.assertNotEqual(self.mod.main(["run"]), 0)
        self.assertTrue((self.root / "boot" / ("vmlinuz-" + K8)).exists())

    def test_it_waits_for_a_game_and_for_the_first_start_of_a_kernel(self):
        for flag in ("run/raye/game-active", "var/lib/raye-kernel/trial", "var/lib/raye-kernel/pending"):
            with self.subTest(flag):
                self.packages.clear()
                self.calls.clear()
                for d in (self.root / "lib/modules").iterdir():
                    d.rmdir()
                self.four()
                (self.root / flag).write_text("")
                self.mod.main(["run"])
                self.assertEqual(self.purges(), [])
                (self.root / flag).unlink()

    def test_it_waits_while_a_kernel_is_put_in_ahead(self):
        self.four()
        before = self.left()
        busy = self.root / "var/lib/raye-kernel/preinstalling"
        busy.parent.mkdir(parents=True, exist_ok=True)
        busy.touch()
        self.mod.main(["run"])
        self.assertEqual(self.left(), before)
        busy.unlink()
        self.mod.main(["run"])
        self.assertNotEqual(self.left(), before)

    def test_nothing_without_the_running_kernels_package(self):
        self.four()
        self.running = "7.3.12-r1-raye"
        self.mod.main(["run"])
        self.assertEqual(self.purges(), [])

    def test_nothing_goes_while_a_kernel_is_half_installed(self):
        for state in ("iU", "iF", "iW", "it", "iH", "iiR"):
            for name in ("linux-image-" + K11, "linux-image-" + K9, "linux-modules-nvidia-595-open-" + K10):
                with self.subTest(state=state, name=name):
                    self.packages.clear()
                    self.calls.clear()
                    for d in (self.root / "lib/modules").iterdir():
                        d.rmdir()
                    self.running = K10
                    self.four()
                    self.packages[name] = state
                    self.mod.main(["run"])
                    self.assertEqual(self.purges(), [])

    def test_nothing_goes_when_another_program_changed_the_kernels_meanwhile(self):
        self.four()
        real = self.run_command

        def run(cmd, timeout=None):
            out = real(cmd, timeout)
            if "-s" in cmd:
                self.packages["linux-image-7.3.12-r1-raye"] = "ii"
            return out
        self.mod.run = run
        self.assertEqual(self.mod.main(["run"]), self.mod.LATER)
        self.assertEqual(self.purges(), [])

    def test_it_comes_back_when_another_program_holds_the_package_lock(self):
        for when in ("before", "meanwhile"):
            with self.subTest(when):
                self.packages.clear()
                for d in (self.root / "lib/modules").iterdir():
                    d.rmdir()
                self.four()
                self.purge_ok = when == "before"
                answers = [True] if when == "before" else [False, True]
                self.mod.locked = lambda: answers.pop(0)
                self.assertEqual(self.mod.main(["run"]), self.mod.LATER)
                self.assertEqual(len(self.left()), 4)

    def test_it_never_queues_behind_another_install(self):
        self.four()
        self.mod.main(["run"])
        self.assertIn("DPkg::Lock::Timeout=0", self.purges()[0])

    # ------------------------------------------------------ started well
    def test_a_good_start_is_written_down_once(self):
        self.four()
        self.started(K10, K11, K9)
        self.mod.main(["run"])
        text = (self.root / "var/lib/raye-kernel/started").read_text()
        self.assertEqual(text.split(), [K11, K10, K9])

    def test_a_start_nobody_signed_in_to_is_not_a_good_one_yet(self):
        self.four()
        (self.root / "run/user/1000").rename(self.root / "run/user/119")
        self.assertEqual(self.mod.main(["run"]), self.mod.LATER)
        self.assertEqual((self.root / "var/lib/raye-kernel/started").read_text().split(), [K10])

    def test_before_an_install_nothing_is_written_down(self):
        self.four()
        self.started(K10, K11)
        self.mod.main(["--before-install"])
        self.assertEqual((self.root / "var/lib/raye-kernel/started").read_text().split(), [K10, K11])
        self.assertEqual(self.left(), sorted([K10, K11]))


class Unit(unittest.TestCase):
    def test_soon_after_each_start(self):
        timer = (HERE / "raye-kernel-clean.timer").read_text()
        self.assertIn("OnBootSec=3min", timer)
        service = (HERE / "raye-kernel-clean.service").read_text()
        self.assertIn("After=graphical.target", service)
        self.assertIn("ConditionKernelCommandLine=!boot=casper", service)
        # a shutdown in the middle would leave packages half removed
        self.assertIn("ExecStart=/usr/libexec/raye-kernel-clean run\n", service)
        self.assertIn("KillMode=mixed", service)
        self.assertIn("TimeoutStartSec=infinity", service)
        self.assertIn("RestartForceExitStatus=%d" % load().LATER, service)
        # and after each kernel apt installs, never in its way
        hook = (HERE / "zz-raye-kernel-clean").read_text()
        self.assertIn("--no-block start raye-kernel-clean.service", hook)
        self.assertTrue(hook.endswith("\nexit 0\n"))
        self.assertTrue(os.access(HERE / "zz-raye-kernel-clean", os.X_OK))
        # systemd never restarts a oneshot unit whose exit status counts as a success
        self.assertIn("\nType=exec\n", service)


if __name__ == "__main__":
    unittest.main()
