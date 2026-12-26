# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for raye-windows-install-into, "Install into a Windows space…"
on an installer's menu.

    python3 -I -m unittest discover -s release/windows/tests
"""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

TOOL = pathlib.Path(__file__).resolve().parent.parent / "raye-windows-install-into"


class InstallInto(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="install-into-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.spaces = self.tmp / "data" / "raye" / "windows"
        self.profiles = self.tmp / "profiles"
        self.bin = self.tmp / "bin"
        for d in (self.spaces, self.profiles, self.bin):
            d.mkdir(parents=True)
        self.exe = self.tmp / "Setup Plugin.exe"
        self.exe.write_bytes(b"MZ")
        self.runner = self.tmp / "runner"
        self.script(self.runner, '#!/bin/sh\nprintf "%%s\\n" "$@" > "%s"\n' % (self.tmp / "ran"))

    @staticmethod
    def script(path, text):
        path.write_text(text)
        path.chmod(0o755)

    def space(self, slug, name=None):
        (self.spaces / slug / "drive_c").mkdir(parents=True)
        if name:
            (self.profiles / ("%s.profile" % slug)).write_text('name="%s"\n' % name)

    def pick(self, answer, rc=0):
        self.script(self.bin / "kdialog", '#!/bin/sh\nprintf "%%s\\n" "$@" > "%s"\n%s\nexit %d\n'
                    % (self.tmp / "asked", 'echo "%s"' % answer if answer else ":", rc))
        r = subprocess.run(["sh", str(TOOL), str(self.exe)], capture_output=True, text=True, timeout=30,
                           env={"PATH": "%s:/usr/bin:/bin" % self.bin, "LANG": "C.UTF-8",
                                "HOME": str(self.tmp), "XDG_DATA_HOME": str(self.tmp / "data"),
                                "RAYE_WINDOWS_PROFILES_PATH": str(self.profiles),
                                "RAYE_RUN_WINDOWS": str(self.runner)})
        return r

    def test_the_picked_space_runs_the_setup(self):
        self.space("fl-studio", "FL Studio")
        self.space("some-tool")
        self.space(".template")
        r = self.pick("FL Studio (fl-studio)")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.tmp / "ran").read_text().splitlines(),
                         ["--space", "fl-studio", "--setup", str(self.exe)])
        asked = (self.tmp / "asked").read_text().splitlines()
        self.assertIn("Install \u201cSetup Plugin.exe\u201d into:", asked)
        self.assertIn("FL Studio (fl-studio)", asked)
        self.assertIn("some-tool (some-tool)", asked)
        self.assertNotIn(".template (.template)", asked)

    def test_a_program_is_called_as_in_start(self):
        self.space("person-setup")
        apps = self.tmp / "data" / "applications"
        apps.mkdir()
        (apps / "raye-win-person-setup-tool.desktop").write_text(
            "[Desktop Entry]\nName=My 100% Tool\nX-Raye-Windows-Space=person-setup\n")
        (apps / "raye-win-person-setup-2-tool.desktop").write_text(
            "[Desktop Entry]\nName=Other\nX-Raye-Windows-Space=person-setup-2\n")
        self.pick("My 100% Tool (person-setup)")
        self.assertIn("My 100% Tool (person-setup)", (self.tmp / "asked").read_text().splitlines())
        self.assertEqual((self.tmp / "ran").read_text().splitlines()[1], "person-setup")

    def test_closing_the_question_runs_nothing(self):
        self.space("fl-studio", "FL Studio")
        self.assertEqual(self.pick("", rc=1).returncode, 0)
        self.assertFalse((self.tmp / "ran").exists())

    def test_no_space_yet_says_so(self):
        self.assertEqual(self.pick("").returncode, 1)
        self.assertIn("There is no Windows space yet", (self.tmp / "asked").read_text())
        self.assertFalse((self.tmp / "ran").exists())

    def test_an_answer_that_is_no_space_runs_nothing(self):
        self.space("fl-studio", "FL Studio")
        self.assertEqual(self.pick("x (../x)").returncode, 1)
        self.assertFalse((self.tmp / "ran").exists())


if __name__ == "__main__":
    unittest.main()


class RegistryFiles(unittest.TestCase):
    def test_the_static_menu_offers_registry_files(self):
        menu = (TOOL.parent / "raye-windows-install-into.desktop").read_text()
        self.assertIn("text/x-ms-regedit;", menu)

