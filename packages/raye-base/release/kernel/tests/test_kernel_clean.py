"""Old kernels go by themselves; the one in use, the last good one, Ubuntu's
newest and a person's own never do. dpkg and apt are played here."""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import pathlib
import re
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parents[1]
K8, K9, K10, K11 = ("7.3.%s-r1-raye" % n for n in (8, 9, 10, 11))
OLD = "7.0.14-44r5-raye"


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
        for d in ("boot/grub", "lib/modules", "var/log/apt", "var/lib/raye-kernel", "run/raye", "run/user/1000", "etc/default"):
            (self.root / d).mkdir(parents=True)
        (self.root / "var/log/apt/history.log").write_text("")
        self.mod = load()
        self.mod.ROOT = str(self.root)
        self.mod.run = self.run_command
        self.running, self.packages, self.depends = K11, {}, {}
        self.drags, self.calls, self.purge_ok, self.grubenv = {}, [], True, ""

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
        if cmd[0] == "apt-mark":
            return 0, ""
        names = cmd[cmd.index("purge") + 1:]
        gone = set(names) | {d for n in names for d in self.drags.get(n, ())}
        if "-s" in cmd:
            return 0, "".join("Purg %s [1]\n" % n for n in sorted(gone))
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

    def test_the_newest_waiting_for_its_first_start_stays(self):
        for rel in (K8, K9, K10, K11):
            self.kernel(rel)
        self.running = K10
        self.follow(K11)
        self.started(K9)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K9, K10, K11]))

    def test_nothing_goes_until_two_good_starts_are_known(self):
        for rel in (OLD, K8, K9, K10):
            self.kernel(rel)
        self.running = K10
        self.follow(K10)
        self.assertEqual(self.mod.main(["run"]), 0)
        self.assertEqual(self.left(), sorted([OLD, K8, K9, K10]))
        self.assertEqual((self.root / "var/lib/raye-kernel/started").read_text().split(), [K10])
        self.running = K9
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K9, K10]))

    def test_a_kernel_that_never_started_is_not_the_way_back(self):
        # Ubuntu's kernel in use, an old Raye one that does not start here
        for rel in (OLD, "7.0.0-43-generic", "7.0.0-42-generic"):
            self.kernel(rel)
        self.running = "7.0.0-43-generic"
        self.mod.main(["run"])
        self.assertEqual(self.purges(), [])

    def test_a_good_start_of_a_removed_kernel_does_not_count(self):
        for rel in (K9, K10, K11):
            self.kernel(rel)
        self.follow(K11)
        self.started(K8)
        self.mod.main(["run"])
        self.assertEqual(self.purges(), [])

    def test_a_persons_kernel_is_the_way_back_only_when_it_started(self):
        for rel in (OLD, K8, K9, K10, K11):
            self.kernel(rel)
        self.follow(K11)
        (self.root / "var/lib/raye-kernel/chosen").write_text(OLD + "\n")
        self.mod.main(["run"])
        self.assertEqual(self.purges(), [])
        self.started(K11, OLD)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([OLD, K11]))

    def test_two_proven_ones_stay_when_the_running_one_is_not_proven(self):
        for rel in (K8, K9, K10, K11):
            self.kernel(rel)
        self.follow(K11)
        self.started(K10, K9, K8)
        self.mod.main(["--before-install"])
        self.assertEqual(self.left(), sorted([K9, K10, K11]))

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

    def test_only_ubuntus_newest_stays(self):
        for rel in ("7.0.0-40-generic", "7.0.0-42-generic", "7.0.0-43-generic", K10, K11):
            self.kernel(rel)
        self.follow(K11)
        self.started(K10)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted(["7.0.0-43-generic", K10, K11]))
        self.assertNotIn("linux-headers-7.0.0-42", self.packages)
        self.assertIn("linux-headers-7.0.0-43", self.packages)

    def test_both_kinds_of_a_v3_computer_follow_their_own_package(self):
        v3 = ["7.3.%s-r1v3-raye" % n for n in (8, 9, 10)]
        for rel in (K8, K9, K10, *v3):
            self.kernel(rel)
        self.running = v3[2]
        self.follow(K10)
        self.follow(v3[2], "raye-kernel-v3")
        self.started(v3[2], v3[1])
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K10, v3[1], v3[2]]))

    def test_what_an_earlier_removal_left_behind_goes(self):
        for rel in (K10, K11):
            self.kernel(rel)
        self.kernel(K8, state="rc")
        self.follow(K11)
        self.started(K10)
        self.mod.main(["run"])
        self.assertNotIn("linux-image-" + K8, self.packages)
        self.assertFalse((self.root / "boot" / ("initrd.img-" + K8)).exists())

    # -------------------------------------------------------- a person's own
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

    def test_a_raye_version_a_person_installed_stays(self):
        self.four()
        self.history("apt install linux-image-%s" % K8, "linux-image-%s:amd64 (7.3.8+raye1)" % K8)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K8, K10, K11]))
        # apt's own autoremove must leave it too
        self.assertIn(["apt-mark", "manual", "linux-image-" + K8], self.calls)

    def test_a_choice_made_in_a_root_shell_counts_too(self):
        self.four()
        self.history("apt install linux-image-%s" % K8, "linux-image-%s:amd64 (7.3.8+raye1)" % K8, person=False)
        self.mod.main(["run"])
        self.assertIn(K8, self.left())

    def test_the_choice_outlives_the_history(self):
        self.four()
        self.history("apt install linux-image-%s" % K8, "linux-image-%s:amd64 (7.3.8+raye1)" % K8)
        self.mod.main(["run"])
        (self.root / "var/log/apt/history.log").write_text("")
        self.mod.main(["run"])
        self.assertIn(K8, self.left())

    def test_a_kernel_put_in_with_dpkg_is_a_persons(self):
        self.four()
        (self.root / "var/log/dpkg.log").write_text(
            "2026-12-01 10:00:00 install linux-image-%s:amd64 <none> 7.3.8+raye1\n" % K8)
        self.mod.main(["run"])
        self.assertIn(K8, self.left())

    def test_what_raye_installed_is_not_a_persons(self):
        self.four()
        image = "linux-image-%s:amd64 (7.3.%s+raye1%s)"
        # Raye Update on its own, asked for with sudo, the first start, a dependency
        self.history("apt-get -q upgrade --with-new-pkgs linux-image-" + K8, image % (K8, 8, ""), person=False)
        self.history("apt-get -q upgrade --with-new-pkgs linux-image-" + K9, image % (K9, 9, ""))
        self.history("apt-get install -y -q /usr/share/raye/kernel/debs/linux-image-%s_7.3.8+raye1_amd64.deb" % K8,
                     image % (K8, 8, ""))
        self.history("apt install linux-raye", image % (K9, 9, ", automatic"))
        (self.root / "var/log/dpkg.log").write_text(
            "2026-12-01 10:00:00 install linux-image-%s:amd64 <none> 7.3.8+raye1\n" % K8)
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K10, K11]))

    def test_a_held_kernel_and_the_start_menus_choice_stay(self):
        self.four()
        self.packages["linux-image-" + K8] = "hi"
        self.grubenv = "saved_entry=gnulinux-advanced-1>gnulinux-%s-advanced-1\n" % K9
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K8, K9, K10, K11]))

    def test_a_graphics_note_of_the_start_menu_keeps_nothing(self):
        for rel in ("7.0.0-42-generic", "7.0.0-43-generic", K10, K11):
            self.kernel(rel)
        self.follow(K11)
        self.started(K10)
        self.grubenv = "raye_gfx_tried=7.0.0-42-generic\nsaved_entry=0\n"
        self.mod.main(["run"])
        self.assertNotIn("7.0.0-42-generic", self.left())

    def test_nothing_goes_when_the_history_cannot_be_read(self):
        self.four()
        (self.root / "var/log/apt/history.log.1.gz").write_text("not gzip")
        self.mod.main(["run"])
        self.assertEqual(self.purges(), [])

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

    def test_on_ubuntus_kernel_without_a_record_no_raye_kernel_goes(self):
        for rel in (K9, K10, K11, "7.0.0-43-generic"):
            self.kernel(rel)
        self.running = "7.0.0-43-generic"
        self.mod.main(["run"])
        self.assertEqual(self.left(), sorted([K9, K10, K11, "7.0.0-43-generic"]))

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
        # systemd never restarts a oneshot unit whose exit status counts as a success
        self.assertIn("\nType=exec\n", service)


if __name__ == "__main__":
    unittest.main()
