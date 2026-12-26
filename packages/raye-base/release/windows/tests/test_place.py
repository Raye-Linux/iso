# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for raye-windows-place and for what raye-run-windows does with it:
the Linux folder a person picks before a new Windows program installs.

    python3 -I -m unittest discover -s release/windows/tests
"""
import json
import os
import pathlib
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_run_windows as base  # noqa: E402

PLACE = HERE.parent / "raye-windows-place"
PROGRAMS = HERE.parent / "raye-windows-programs"

# answers come one per line from FAKE_ANSWERS: "yes", "no", "cancel" or a
# folder for the folder picker; every question is written down
KDIALOG = r"""#!/usr/bin/python3 -I
import os, sys
sys.stdout.reconfigure(errors="surrogateescape")
log = os.environ["FAKE_LOG"]
with open(log + ".asked", "a") as f:
    f.write(repr(sys.argv[1:]) + "\n")
if "--error" in sys.argv or "--sorry" in sys.argv:
    sys.exit(0)
path = log + ".answers"
answers = open(path, errors="surrogateescape").read().splitlines() if os.path.exists(path) else []
if not answers:
    sys.exit(2)
open(path, "w", errors="surrogateescape").write("".join(a + "\n" for a in answers[1:]))
if "--getexistingdirectory" in sys.argv:
    if answers[0] == "cancel":
        sys.exit(1)
    print(answers[0])
    sys.exit(0)
sys.exit({"yes": 0, "no": 1}.get(answers[0], 2))
"""

INSPECT = """#!/bin/sh
case "$1" in *setup*|*.msi) echo '{"installer": "nsis"}' ;; *) echo '{"installer": null}' ;; esac
"""

NOTIFY = '#!/bin/sh\nfor a; do printf "%s\\n" "$a"; done >> "$FAKE_LOG.notified"\n'


class Place(base.RunWindows):
    """The runner's own fixture, with the place tool and its dialogs."""

    def setUp(self):
        super().setUp()
        self.script(self.system / "kdialog", KDIALOG)
        self.script(self.system / "notify-send", NOTIFY)
        self.script(self.tmp / "inspect", INSPECT)
        self.env.update(RAYE_WINDOWS_PLACE=str(PLACE), DISPLAY=":99",
                        RAYE_WINDOWS_INSPECT=str(self.tmp / "inspect"))
        self.setup = self.tmp / "good-tool-setup.exe"
        self.setup.write_bytes(b"MZ")
        self.spaces = self.home / ".local/share/raye/windows"
        self.space = self.spaces / "good-tool-setup"
        self.games = self.home / "Games"
        self.games.mkdir()
        self.own = self.games / "good-tool"

    def answers(self, *lines):
        (self.tmp / "calls.log.answers").write_text("".join(l + "\n" for l in lines))

    def asked(self):
        p = self.tmp / "calls.log.asked"
        return p.read_text().splitlines() if p.exists() else []

    def notified(self):
        p = self.tmp / "calls.log.notified"
        return p.read_text() if p.exists() else ""

    def commands(self):
        return [l.split("|")[3] for l in self.log.read_text().splitlines() if l.count("|") >= 3]

    def record(self):
        return json.loads((self.space / ".raye-place").read_text())

    def installs(self, folder, name="Good Tool", files=("tool.exe",)):
        """the fake Wine puts a program in folder when it runs the setup"""
        extra = "".join("echo x > '%s/%s/%s'\n" % (folder, name, f) for f in files)
        self.script(self.raye / "bin" / "wine", base.FAKE_WINE.replace(
            'case "$1" in\nwineboot', 'case "$1" in\n*setup.exe) mkdir -p "%s/%s"\n%s;;\nwineboot'
            % (folder, name, extra)))

    # a class of its own: the fixture's tests are not run a second time


for name in [n for n in dir(base.RunWindows) if n.startswith("test_")]:
    setattr(Place, name, None)


class Asking(Place):
    def test_a_new_installer_shows_the_linux_folder_and_yes_keeps_it(self):
        self.answers("yes")
        self.run_it(str(self.setup))
        self.assertEqual(len(self.asked()), 1)
        self.assertIn("~/.local/share/raye/windows/good-tool-setup", self.asked()[0])
        self.assertFalse((self.space / ".raye-place").exists())
        self.assertTrue(any(c == str(self.setup) for c in self.commands()))

    def test_cancel_installs_nothing(self):
        self.answers("cancel")
        self.run_it(str(self.setup))
        self.assertEqual(self.commands(), [])
        self.assertFalse(self.space.exists())

    def test_a_picked_folder_is_what_windows_calls_program_files(self):
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        self.assertIn("~/Games", self.asked()[-1])
        r = self.record()
        # a folder of the program's own, never the picked one
        self.assertEqual(r["folder"], str(self.own))
        self.assertIn("~/Games/good-tool", self.asked()[-1])
        reg = (self.space / ".raye-place.reg").read_text()
        win = r["windows"].replace("\\", "\\\\")
        for name in ("ProgramFilesDir", "ProgramFilesDir (x86)", "ProgramW6432Dir"):
            self.assertEqual(reg.count('"%s"="%s"' % (name, win)), 2, name)
        self.assertNotIn("CommonFilesDir", reg)
        cmds = self.commands()
        imported = [i for i, c in enumerate(cmds) if "regedit" in c and ".raye-place.reg" in c]
        self.assertTrue(imported)
        self.assertLess(imported[0], cmds.index(str(self.setup)))

    def test_the_windows_path_leads_to_the_picked_folder(self):
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        drive, rest = self.record()["windows"].split(":", 1)
        link = self.space / "dosdevices" / (drive.lower() + ":")
        if drive != "Z":
            self.assertTrue(link.is_symlink())
        root = "/" if drive == "Z" else os.path.realpath(link)
        self.assertEqual(os.path.realpath(root + rest.replace("\\", "/")), os.path.realpath(self.own))

    def test_a_program_that_is_no_installer_is_not_asked_about(self):
        self.run_it()
        self.assertEqual(self.asked(), [])

    def test_a_space_that_is_there_is_not_asked_about_again(self):
        (self.space / "drive_c").mkdir(parents=True)
        self.run_it(str(self.setup))
        self.assertEqual(self.asked(), [])

    def test_the_store_and_quiet_setups_are_not_asked_about(self):
        self.run_it(str(self.setup), "--args", "/S")
        self.assertEqual(self.asked(), [])
        other = self.tmp / "other-setup.exe"
        other.write_bytes(b"MZ")
        self.run_it(str(other), RAYE_WINDOWS_SETTLE="35")
        self.assertEqual(self.asked(), [])

    def test_no_screen_no_question(self):
        self.run_it(str(self.setup), DISPLAY="")
        self.assertEqual(self.asked(), [])

    def test_the_question_is_in_the_language_of_the_session(self):
        self.answers("yes")
        self.run_it(str(self.setup), LANG="fr_FR.UTF-8")
        self.assertIn("Dossier", self.asked()[0])

    def test_folders_that_cannot_work_are_refused_in_words(self):
        bad = self.home / "What?"
        bad.mkdir()
        self.answers("no", str(bad), "no", str(self.spaces), "no", "/proc", "yes")
        self.run_it(str(self.setup))
        self.assertEqual(sum("--sorry" in a for a in self.asked()), 3)
        self.assertFalse((self.space / ".raye-place").exists())

    def test_wine_updates_do_not_forget_the_folder(self):
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        self.log.write_text("")
        (self.raye / "share/wine/wine.inf").write_text("newer\n")
        os.utime(self.raye / "share/wine/wine.inf", (1, 1))
        self.run_it("--space", "good-tool-setup", "--run", "C:\\x\\y.exe")
        cmds = self.commands()
        update = [i for i, c in enumerate(cmds) if "--update" in c]
        again = [i for i, c in enumerate(cmds) if ".raye-place.reg" in c]
        usual = [i for i, c in enumerate(cmds) if ".raye-usual.reg" in c]
        self.assertTrue(update and again and usual)
        self.assertLess(update[0], again[0])
        # Wine's own Internet Explorer and WordPad stay out of the picked folder
        self.assertLess(usual[0], update[0])

    def test_the_folder_comes_back_after_a_power_cut_between_the_two(self):
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        self.log.write_text("")
        (self.space / ".raye-usual-now").touch()
        self.run_it("--space", "good-tool-setup", "--run", "C:\\x\\y.exe")
        self.assertEqual(len([c for c in self.commands() if ".raye-place.reg" in c]), 1)
        self.assertFalse((self.space / ".raye-usual-now").exists())

    def test_a_folder_windows_cannot_name_is_refused(self):
        bad = self.home / "Games."
        bad.mkdir()
        self.answers("no", str(bad), "yes")
        self.run_it(str(self.setup))
        self.assertEqual(sum("--sorry" in a for a in self.asked()), 1)

    def test_a_name_with_markup_is_plain_in_the_question(self):
        self.script(self.system / "raye-windows", '#!/bin/sh\n[ "$1" != info ] || echo \'{"name": "<h1>Tool</h1>"}\'\n')
        self.answers("yes")
        self.run_it(str(self.setup))
        self.assertNotIn("<", self.asked()[0])

    def lists_nothing(self):
        self.script(self.system / "raye-windows", '#!/bin/sh\n[ "$1" != list ] || printf "[\\n]\\n"\n')

    def test_after_a_cancelled_install_the_folder_is_asked_again(self):
        self.lists_nothing()
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        other = self.home / "Other"
        other.mkdir()
        self.answers("no", str(other), "yes")
        self.run_it(str(self.setup))
        self.assertEqual(self.record()["folder"], str(other / "good-tool"))
        self.assertFalse(self.own.exists())

    def test_asked_again_the_usual_folder_is_the_usual_one(self):
        self.lists_nothing()
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        self.log.write_text("")
        self.answers("yes")
        self.run_it(str(self.setup))
        self.assertFalse((self.space / ".raye-place").exists())
        self.assertFalse((self.space / ".raye-place.reg").exists())
        self.assertTrue(any(".raye-usual.reg" in c for c in self.commands()))
        self.assertFalse(any(".raye-place.reg" in c for c in self.commands()))

    def test_a_second_double_click_waits_for_the_first(self):
        self.lists_nothing()
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        record = (self.space / ".raye-place").read_text()
        started = pathlib.Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19]
        lock = self.spaces / ".installing-good-tool-setup"
        self.assertFalse(lock.exists())
        lock.write_text("%d %s\n" % (os.getpid(), started))
        self.log.write_text("")
        self.answers("yes")
        questions = len(self.asked())
        self.run_it(str(self.setup))
        self.assertEqual(len(self.asked()), questions)
        self.assertEqual(self.commands(), [])
        self.assertIn("already being installed", self.notified())
        self.assertEqual((self.space / ".raye-place").read_text(), record)
        # one that is gone holds nothing
        lock.write_text("%d 1\n" % os.getpid())
        self.run_it(str(self.setup))
        self.assertGreater(len(self.asked()), questions)

    def test_the_tool_failing_is_not_a_cancel(self):
        tool = self.tmp / "broken"
        self.script(tool, "#!/bin/sh\necho junk\nexit 1\n")
        self.run_it(str(self.setup), RAYE_WINDOWS_PLACE=str(tool))
        self.assertIn(str(self.setup), self.commands())
        self.assertFalse((self.space / ".raye-place").exists())

    def test_a_folder_that_is_not_text_is_refused(self):
        bad = os.fsencode(self.home) + b"/caf\xe9"
        os.mkdir(bad)
        with open(self.tmp / "calls.log.answers", "wb") as f:
            f.write(b"no\n" + bad + b"\nyes\n")
        self.run_it(str(self.setup))
        self.assertEqual(sum("--sorry" in a for a in self.asked()), 1)

    def test_an_upgrade_cut_by_a_power_cut_is_done_again(self):
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        self.log.write_text("")
        (self.space / ".raye-usual-now").touch()
        inf = self.raye / "share/wine/wine.inf"
        (self.space / ".update-timestamp").write_text("%d\n" % inf.stat().st_mtime)
        self.run_it("--space", "good-tool-setup", "--run", "C:\\x\\y.exe")
        self.assertTrue(any("--update" in c for c in self.commands()))


class Running(Place):
    def setUp(self):
        super().setUp()
        self.answers("no", str(self.games), "yes")
        self.installs(self.own, files=("tool.exe", "read me.txt"))
        self.run_it(str(self.setup))
        self.tool = self.own / "Good Tool" / "tool.exe"
        self.win = self.record()["windows"] + "\\Good Tool\\tool.exe"
        self.log.write_text("")

    def test_the_program_folder_is_remembered(self):
        self.assertEqual(self.record()["programs"], [str(self.own / "Good Tool")])

    def test_it_starts_in_its_own_folder(self):
        self.run_it("--space", "good-tool-setup", "--run", self.win)
        self.assertEqual(os.path.realpath((self.tmp / "calls.log.pwd").read_text().strip()),
                         os.path.realpath(self.tool.parent))

    def test_opened_from_files_it_runs_in_its_space(self):
        self.run_it(str(self.tool))
        self.assertEqual(self.commands()[-1], self.win)
        self.assertEqual(sorted(p.name for p in self.spaces.iterdir()), ["good-tool-setup"])

    def test_a_folder_beside_it_is_not_its_space(self):
        other = self.games / "Good Tool 2"
        other.mkdir()
        (other / "a.exe").write_bytes(b"MZ")
        self.run_it(str(other / "a.exe"))
        self.assertTrue((self.spaces / "a").exists())

    def test_a_missing_disk_is_said_and_nothing_starts(self):
        self.games.rename(self.home / "Unplugged")
        self.run_it("--space", "good-tool-setup", "--run", self.win, rc=5)
        self.assertEqual(self.commands(), [])
        self.assertIn("~/Games", self.asked()[-1])
        self.assertFalse(self.games.exists())

    def tool_call(self, *args):
        return base.subprocess.run([sys.executable, "-I", str(PLACE), *map(str, args)], text=True, capture_output=True,
                                   env=dict(self.env, FAKE_LOG=str(self.tmp / "calls.log")))

    def test_a_program_on_c_starts_without_the_unused_folder(self):
        record = self.record()
        record["programs"] = []
        (self.space / ".raye-place").write_text(json.dumps(record))
        self.games.rename(self.home / "Unplugged")
        self.run_it("--space", "good-tool-setup", "--run", "C:\\x\\y.exe")
        self.assertTrue(self.commands())

    def test_a_second_program_gets_a_folder_of_its_own(self):
        other = self.tmp / "good-tool-install.exe"
        other.write_bytes(b"MZ")
        self.answers("no", str(self.games), "yes")
        self.run_it(str(other))
        record = json.loads((self.spaces / "good-tool-install/.raye-place").read_text())
        self.assertEqual(record["folder"], str(self.games / "good-tool 2"))

    def test_what_the_person_puts_in_the_picked_folder_is_never_taken(self):
        for photos in (self.games / "My photos", self.home / "My photos"):
            photos.mkdir()
            (photos / "a.jpg").write_text("x")
        (self.games / "My photos/viewer.exe").write_text("MZ")
        self.tool_call("landed", self.space)
        self.assertEqual(self.record()["programs"], [str(self.own / "Good Tool")])
        self.assertEqual(self.tool_call("space-of", self.games / "My photos/viewer.exe").returncode, 1)
        self.tool_call("gone", self.space)
        self.assertNotIn("photos", self.notified())

    def test_installed_again_it_finds_the_files_it_had_left(self):
        self.uninstaller("rm '%s'\n" % self.tool)
        self.run_it("--space", "good-tool-setup", "--uninstall", '"%s"' % self.win)
        base.shutil.rmtree(self.space)
        self.answers("no", str(self.games), "yes")
        self.installs(self.own)
        self.run_it(str(self.setup))
        self.assertEqual(self.record()["folder"], str(self.own))
        self.assertTrue((self.own / "Good Tool/read me.txt").exists())

    def test_two_programs_of_one_maker_share_a_folder_in_silence(self):
        acme = self.own / "Acme"
        for name in ("Alpha", "Beta"):
            (acme / name).mkdir(parents=True)
            (acme / name / "a.exe").write_text("MZ")
        self.tool_call("landed", self.space)
        apps = self.home / ".local/share/applications"
        apps.mkdir(parents=True, exist_ok=True)
        (apps / "raye-win-good-tool-setup-beta.desktop").write_text(
            "[Desktop Entry]\nPath=%s\nX-Raye-Windows-Space=good-tool-setup\nX-Raye-Windows-Target=Z:\\\\x\\\\a.exe\n"
            % (acme / "Beta"))
        counted = self.tool_call("count", self.space).stdout
        (acme / "Alpha/a.exe").unlink()
        self.tool_call("left", self.space, counted, "Alpha")
        self.assertNotIn("Beta", self.notified())
        # without Beta's entry nothing says it is still installed
        (apps / "raye-win-good-tool-setup-beta.desktop").unlink()
        self.tool_call("left", self.space, counted, "Alpha")
        self.assertIn("a.exe", self.notified())

    def test_with_nothing_left_the_folder_goes_and_the_picked_one_stays(self):
        self.uninstaller("rm '%s'/*\n" % self.tool.parent)
        self.run_it("--space", "good-tool-setup", "--uninstall", '"%s"' % self.win)
        self.assertFalse(self.own.exists())
        self.assertTrue(self.games.exists())

    def test_a_deleted_folder_does_not_stop_what_is_on_c(self):
        base.shutil.rmtree(self.own)
        for args in (("--run", "C:\\x\\y.exe"), ("--uninstall", '"C:\\x\\u.exe" /S'), ("--uninstall", "MsiExec.exe /X{1}")):
            self.log.write_text("")
            self.run_it("--space", "good-tool-setup", *args)
            self.assertTrue(self.commands(), args)

    def test_a_damaged_record_does_not_stop_the_start(self):
        for text in ('{"folder": "%s"}' % self.own, "{", "[]", '{"folder": 3}'):
            (self.space / ".raye-place").write_text(text)
            self.log.write_text("")
            self.run_it("--space", "good-tool-setup", "--run", "C:\\x\\y.exe")
            self.assertTrue(self.commands(), text)

    def test_another_disk_at_the_same_place_is_not_the_programs(self):
        # /proc is a mount of its own on every PC
        self.script(self.system / "findmnt", '#!/bin/sh\ncase $* in *--mountpoint*) echo OTHER ;; esac\n')
        record = dict(self.record(), mount="/proc", uuid="MINE", drive="p")
        (self.space / ".raye-place").write_text(json.dumps(record))
        self.run_it("--space", "good-tool-setup", "--run", self.win, rc=5)
        self.assertIn("good-tool is on a disk that isn't connected", self.asked()[-1])

    def test_a_record_counts_only_with_its_mark(self):
        # "Tool 1.0" was cancelled, "Tool 1.1" got the same folder
        (self.own / ".raye-program").write_text("other-space\n")
        before = self.record()
        counted = self.tool_call("count", self.space).stdout
        self.assertEqual(self.tool_call("space-of", self.tool).returncode, 1)
        self.tool.unlink()
        self.tool_call("landed", self.space)
        self.tool_call("left", self.space, counted, "Good Tool")
        self.tool_call("gone", self.space)
        self.assertNotIn("left files", self.notified())
        self.assertEqual(self.record()["programs"], before["programs"])
        self.assertEqual((self.own / ".raye-program").read_text(), "other-space\n")

    def test_an_installer_still_open_keeps_its_folder(self):
        base.shutil.rmtree(self.own / "Good Tool")
        self.tool_call("landed", self.space)
        self.assertTrue((self.own / ".raye-program").exists())
        # its second process puts the program there: known from its first start
        (self.own / "Good Tool").mkdir()
        self.tool.write_text("MZ")
        self.script(self.system / "raye-windows", '#!/bin/sh\n[ "$1" != list ] || printf "[\\n]\\n"\n')
        self.assertEqual(self.tool_call("unused", self.space).returncode, 1)
        self.run_it("--space", "good-tool-setup", "--run", self.win)
        self.assertEqual(self.record()["programs"], [str(self.own / "Good Tool")])
        self.games.rename(self.home / "Unplugged")
        self.run_it("--space", "good-tool-setup", "--run", self.win, rc=5)

    def test_a_program_right_in_its_folder_is_known(self):
        base.shutil.rmtree(self.own / "Good Tool")
        (self.own / "tool.exe").write_text("MZ")
        self.tool_call("landed", self.space)
        self.assertEqual(self.record()["programs"], [str(self.own)])

    def test_the_first_folder_goes_when_another_is_picked(self):
        base.shutil.rmtree(self.own / "Good Tool")
        self.tool_call("landed", self.space)
        self.assertTrue(self.own.exists())
        self.script(self.system / "raye-windows", '#!/bin/sh\n[ "$1" != list ] || printf "[\\n]\\n"\n')
        other = self.home / "Other"
        other.mkdir()
        self.script(self.raye / "bin" / "wine", base.FAKE_WINE)
        self.answers("no", str(other), "yes")
        self.run_it(str(self.setup))
        self.assertFalse(self.own.exists())
        self.assertTrue((other / "good-tool").exists())
        self.answers("yes")
        self.run_it(str(self.setup))
        self.assertFalse((other / "good-tool").exists())
        self.assertTrue(other.exists())

    def test_two_questions_at_once_do_not_end_in_one_folder(self):
        # while this question is open, another setup of that name takes the folder
        other = self.tmp / "good-tool-install.exe"
        other.write_bytes(b"MZ")
        base.shutil.rmtree(self.own)
        dialog = (self.system / "kdialog").read_text().replace('sys.exit({"yes"', '''d = %r
if "good-tool" in sys.argv[-1] and "~/Games" in sys.argv[-1] and not os.path.exists(d):
    os.mkdir(d)
    open(d + "/.raye-program", "w").write("other-space")
sys.exit({"yes"''' % str(self.own))
        (self.system / "kdialog").write_text(dialog)
        self.answers("no", str(self.games), "yes", "yes")
        self.run_it(str(other))
        self.assertIn("~/Games/good-tool 2", self.asked()[-1])
        record = json.loads((self.spaces / "good-tool-install/.raye-place").read_text())
        self.assertEqual(record["folder"], str(self.games / "good-tool 2"))
        self.assertEqual((self.own / ".raye-program").read_text(), "other-space")

    def test_an_uninstaller_that_takes_the_whole_folder_leaves_no_program(self):
        counted = self.tool_call("count", self.space).stdout
        base.shutil.rmtree(self.own)
        self.tool_call("left", self.space, counted, "Good Tool")
        self.assertEqual(self.record()["programs"], [])

    def test_what_is_installed_into_the_space_later_is_known_too(self):
        self.installs(self.own, name="Add-on")
        self.run_it("--space", "good-tool-setup", "--setup", str(self.setup))
        self.assertIn(str(self.own / "Add-on"), self.record()["programs"])

    def test_a_removed_space_says_what_stays_in_the_folder(self):
        self.tool_call("gone", self.space)
        self.assertIn("~/Games/good-tool: Good Tool/", self.notified())
        self.assertTrue(self.tool.exists())

    def test_a_disk_under_another_name_brings_its_entries_along(self):
        old, new = self.tmp / "Disk", self.tmp / "Disk_1"
        record = self.record()
        record.update(folder=str(old / "Games"), mount=str(old), drive="p", uuid="12AB-34CD",
                      programs=[str(old / "Games/Good Tool")])
        (self.space / ".raye-place").write_text(json.dumps(record))
        new.mkdir()
        self.games.rename(new / "Games")
        self.script(self.system / "findmnt", '#!/bin/sh\ncase $* in *UUID=12AB-34CD*) echo "%s" ;; esac\n' % new)
        for tool in ("raye-windows", "raye-windows-programs"):
            self.script(self.system / tool, '#!/bin/sh\necho "%s $*" >> "$FAKE_LOG.tools"\n' % tool)
        subprocess = base.subprocess
        done = subprocess.run([sys.executable, "-I", str(PLACE), "check", str(self.space)],
                              env=dict(self.env, FAKE_LOG=str(self.tmp / "calls.log")))
        self.assertEqual(done.returncode, 0)
        self.assertEqual(self.record()["folder"], str(new / "Games"))
        self.assertEqual((self.tmp / "calls.log.tools").read_text().split("\n")[:2],
                         ["raye-windows scan good-tool-setup", "raye-windows-programs "])

    def test_the_windows_programs_folder_links_to_it(self):
        base.subprocess.run([sys.executable, "-I", str(PROGRAMS)], env=self.env, check=True)
        link = self.home / "Windows programs" / "Good Tool"
        self.assertEqual(os.readlink(link), str(self.own / "Good Tool"))
        # and it goes with the program
        base.shutil.rmtree(self.own / "Good Tool")
        base.subprocess.run([sys.executable, "-I", str(PROGRAMS)], env=self.env, check=True)
        self.assertFalse(os.path.lexists(link))

    def test_the_link_goes_even_after_its_space(self):
        sync = [sys.executable, "-I", str(PROGRAMS)]
        base.subprocess.run(sync, env=self.env, check=True)
        base.shutil.rmtree(self.space)
        base.subprocess.run(sync, env=self.env, check=True)
        self.assertFalse(os.path.lexists(self.home / "Windows programs" / "Good Tool"))
        self.assertTrue(self.tool.exists())

    def uninstaller(self, script):
        self.script(self.raye / "bin" / "wine", "#!/bin/sh\ncase $1 in *tool.exe) ;; *) exit 0 ;; esac\n" + script)

    def test_uninstall_says_what_it_left(self):
        self.uninstaller("rm '%s'\n" % self.tool)
        self.run_it("--space", "good-tool-setup", "--uninstall", '"%s"' % self.win, "--name", "Good Tool")
        self.assertIn("~/Games/good-tool/Good Tool", self.notified())
        # the notification centre cuts a long title: the name there, the sentence below
        title, body = self.notified().splitlines()[-2:]
        self.assertEqual(title, "Good Tool")
        self.assertIn("~/Games/good-tool/Good Tool", body)
        self.assertTrue((self.tool.parent / "read me.txt").exists())

    def test_no_language_says_what_may_be_deleted(self):
        text = PLACE.read_text()
        kept = re.findall(r'"kept": "(.*)",', text)
        self.assertEqual(len(kept), 9)
        for line in kept:
            self.assertTrue(line.endswith("%(files)s."), line)

    def test_uninstall_tidies_an_empty_folder_and_keeps_the_picked_one(self):
        self.uninstaller("rm '%s'/*\n" % self.tool.parent)
        self.run_it("--space", "good-tool-setup", "--uninstall", '"%s"' % self.win)
        self.assertFalse(self.tool.parent.exists())
        self.assertTrue(self.games.exists())
        self.assertNotIn("Games", self.notified())

    def test_a_cancelled_uninstall_says_nothing(self):
        self.uninstaller("exit 0\n")
        self.run_it("--space", "good-tool-setup", "--uninstall", '"%s"' % self.win)
        self.assertNotIn("Games", self.notified())
        self.assertTrue(self.tool.exists())


class Pieces(Place):
    """Microsoft's own pieces keep the usual folders: the 32-bit and the
    64-bit .NET would overwrite each other in one picked folder."""

    def order(self):
        return [("usual" if ".raye-usual.reg" in l else "place" if ".raye-place.reg" in l else
                 "tricks" if l.startswith("tricks") else "setup" if "runtime.exe" in l or "setup.exe" in l else "")
                for l in self.log.read_text().splitlines()]

    def test_dotnet_is_added_with_the_usual_folders(self):
        env = self.needs_tool("dotnetdesktop8")
        self.script(self.tmp / "private/winetricks", '#!/bin/sh\necho "tricks $*" >> "$FAKE_LOG"\n')
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup), **env)
        order = [o for o in self.order() if o]
        at = order.index("tricks")
        self.assertEqual(order[at - 1:at + 2], ["usual", "tricks", "place"], order)
        usual = (self.space / ".raye-usual.reg").read_text()
        self.assertIn('"ProgramFilesDir"="C:\\\\Program Files"', usual)
        self.assertIn('"ProgramFilesDir"="C:\\\\Program Files (x86)"', usual)

    def test_a_space_with_the_usual_folder_is_left_alone(self):
        env = self.needs_tool("dotnetdesktop8")
        self.answers("yes")
        self.run_it(str(self.setup), **env)
        self.assertNotIn("usual", self.order())


class Runtimes(Place):
    """Microsoft's .NET or WebView2 installer, opened by hand."""

    def setUp(self):
        super().setUp()
        self.file = self.tmp / "runtime.exe"
        self.file.write_bytes(b"MZ")
        into = self.tmp / "install-into"
        self.env["RAYE_WINDOWS_INSTALL_INTO"] = str(into)
        self.script(into, '#!/bin/sh\necho "into $*" >> "$FAKE_LOG"\n')

    def told(self, answer):
        tool = self.tmp / "needs"
        self.script(tool, '#!/bin/sh\n[ "$1" = --runtime ] && echo "%s"\nexit 0\n' % answer)
        self.env["RAYE_WINDOWS_NEEDS"] = str(tool)

    def test_raye_says_it_brings_it_and_makes_no_space(self):
        self.told(".NET 8|yes")
        self.run_it(str(self.file))
        self.assertEqual(self.commands(), [])
        self.assertIn("Raye adds .NET 8 by itself", self.asked()[0])
        self.assertFalse((self.spaces / "runtime").exists())

    def test_with_programs_there_it_can_go_into_one(self):
        self.told(".NET 8|yes")
        self.make_space("7-zip")
        self.answers("no")
        self.run_it(str(self.file))
        self.assertNotIn("into", self.log.read_text())
        self.answers("yes")
        self.run_it(str(self.file))
        self.assertIn("into %s" % self.file, self.log.read_text())

    def test_what_raye_does_not_bring_is_said_as_it_is(self):
        self.told("WebView2|no")
        self.run_it(str(self.file))
        self.assertNotIn("by itself", self.asked()[0])
        self.assertIn("WebView2", self.asked()[0])
        self.assertEqual(self.commands(), [])

    def test_the_store_and_install_into_are_not_asked(self):
        self.told(".NET 8|yes")
        self.make_space("7-zip")
        self.run_it("--space", "7-zip", "--setup", str(self.file))
        self.assertEqual(self.asked(), [])
        self.assertIn(str(self.file), self.commands())
        self.log.write_text("")
        self.run_it(str(self.file), RAYE_WINDOWS_SETTLE="1")
        self.assertEqual(self.asked(), [])

    def test_in_a_picked_folder_it_still_uses_the_usual_folders(self):
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        self.log.write_text("")
        self.told(".NET 8|yes")
        self.run_it("--space", "good-tool-setup", "--setup", str(self.file))
        order = [o for o in Pieces.order(self) if o]
        self.assertEqual(order[-3:], ["usual", "setup", "place"])


class Landing(Place):
    def test_an_installer_that_chose_for_itself_is_said(self):
        self.answers("no", str(self.games), "yes")
        c = self.space / "drive_c/Program Files"
        self.installs(c)
        self.run_it(str(self.setup))
        self.assertIn("~/.local/share/raye/windows/good-tool-setup", self.notified())
        self.assertEqual(self.record()["programs"], [])

    def test_nothing_installed_nothing_said(self):
        self.answers("no", str(self.games), "yes")
        self.run_it(str(self.setup))
        self.assertNotIn("Games", self.notified())


class Commands(Place):
    ENTRY = "\n".join((
        "[Desktop Entry]", "Type=Application", "Name=Good Tool",
        r'Exec=raye-run-windows --space good-tool-setup --run "C:\\\\Good\\\\tool.exe"',
        "X-Raye-Windows-Space=good-tool-setup", ""))

    def setUp(self):
        super().setUp()
        (self.space / "drive_c").mkdir(parents=True)
        self.apps = self.home / ".local/share/applications"
        self.apps.mkdir(parents=True)
        self.entry = self.apps / "raye-win-good-tool-setup-good-tool.desktop"
        self.entry.write_text(self.ENTRY)
        self.bin = self.spaces / ".commands"

    def sync(self):
        base.subprocess.run([sys.executable, "-I", str(PROGRAMS)], env=self.env, check=True)

    def test_a_program_is_a_command_named_like_it(self):
        self.sync()
        command = self.bin / "good-tool"
        self.assertTrue(os.access(command, os.X_OK))
        runner = self.system / "raye-run-windows"
        self.script(runner, '#!/bin/sh\nfor a; do printf "[%s]" "$a"; done\n')
        doc = self.tmp / "my file.txt"
        doc.write_text("x")
        r = base.subprocess.run([str(command), str(doc), "--fast mode"], env=self.env,
                                capture_output=True, text=True, check=True)
        self.assertEqual(r.stdout, "[--space][good-tool-setup][--run][C:\\Good\\tool.exe][--][%s][--fast mode]" % doc)

    def test_a_dollar_in_the_folder_reaches_the_program(self):
        name = "raye-win-good-tool-setup-money.desktop"
        (self.apps / name).write_text(self.ENTRY.replace("Name=Good Tool", "Name=Money").replace(
            r"C:\\\\Good\\\\tool.exe", r"C:\\\\A\\$B\\\\tool.exe"))
        self.sync()
        self.assertIn("C:\\A$B\\tool.exe'", (self.bin / "money").read_text())

    def test_what_is_not_ours_among_the_commands_stays(self):
        (self.bin / "mine").mkdir(parents=True)
        (self.bin / "link").symlink_to("/nowhere")
        self.sync()
        self.assertTrue((self.bin / "good-tool").exists())
        self.assertTrue((self.bin / "link").is_symlink())

    def test_the_commands_come_last_on_the_path_once(self):
        snippet = HERE.parent / "raye-windows-commands.sh"
        r = base.subprocess.run(["sh", "-c", '. "$0"; . "$0"; echo "$PATH"', str(snippet)],
                                env={"PATH": "/usr/bin:/bin", "HOME": "/home/x"}, capture_output=True, text=True)
        self.assertEqual(r.stdout.strip().split(":")[2:],
                         ["/usr/lib/raye/windows/commands", "/home/x/.local/share/raye/windows/.commands"])

    def test_the_command_goes_with_the_program_and_others_stay(self):
        self.sync()
        mine = self.bin / "mine"
        mine.write_text("#!/bin/sh\n")
        self.entry.unlink()
        self.sync()
        self.assertFalse((self.bin / "good-tool").exists())
        self.assertTrue(mine.exists())

    def test_words_after_the_dashes_reach_the_program_whole(self):
        doc = self.tmp / "my file.txt"
        doc.write_text("x")
        self.script(self.raye / "bin" / "wine", '#!/bin/sh\nfor a; do printf "[%s]" "$a"; done > "$FAKE_LOG.argv"\n')
        self.run_it("--space", "good-tool-setup", "--run", "C:\\Good\\tool.exe", "--", str(doc), "--fast mode", "/quit")
        self.assertEqual((self.tmp / "calls.log.argv").read_text(),
                         "[C:\\Good\\tool.exe][Z:%s][--fast mode][/quit]" % str(doc).replace("/", "\\"))


if __name__ == "__main__":
    unittest.main()
