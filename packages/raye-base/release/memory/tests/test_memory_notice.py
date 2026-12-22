#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""python3 -I -m unittest discover -s release/memory/tests"""
import os
import pathlib
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
TOOL = HERE / "raye-memory-notice"


class MemoryNotice(unittest.TestCase):
    def notice(self, unit, result="oom-kill", lang="en_US.UTF-8", entries=()):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            (tmp / "bin").mkdir()
            (tmp / "share/applications").mkdir(parents=True)
            for name, text in entries:
                (tmp / "share/applications" / name).write_text(text)
            fake = tmp / "bin/notify-send"
            fake.write_text("#!/bin/sh\nprintf '%%s\\n' \"$@\" > '%s'\n" % (tmp / "log"))
            fake.chmod(0o755)
            env = {"PATH": "%s:/usr/bin:/bin" % (tmp / "bin"), "HOME": str(tmp), "LANG": lang,
                   "XDG_DATA_DIRS": str(tmp / "share"), "MONITOR_UNIT": unit, "MONITOR_SERVICE_RESULT": result}
            self.assertEqual(subprocess.run([str(TOOL)], env=env).returncode, 0)
            log = tmp / "log"
            return log.read_text().splitlines()[-2:] if log.exists() else None

    def test_a_program_closed_for_lack_of_memory_is_named(self):
        entry = ("org.raye.windows.tiktok_live_studio.desktop",
                 "[Desktop Entry]\nName=TikTok LIVE Studio\n[Desktop Action x]\nName=Other\n")
        got = self.notice("app-org.raye.windows.tiktok_live_studio@ab12.service", entries=[entry])
        self.assertEqual(got[0], "TikTok LIVE Studio was closed")
        self.assertIn("ran out of memory", got[1])

    def test_escaped_names_and_languages(self):
        entry = ("raye-files.desktop", "[Desktop Entry]\nName=Files\nName[fr]=Fichiers\n")
        got = self.notice(r"app-raye\x2dfiles@ab.service", lang="fr_FR.UTF-8", entries=[entry])
        self.assertEqual(got[0], "Fichiers a été fermé")

    def test_a_scope_and_a_missing_entry(self):
        self.assertEqual(self.notice("app-steam-1234.scope")[0], "steam was closed")

    def test_other_failures_stay_silent(self):
        for result in ("exit-code", "signal", "core-dump", ""):
            self.assertIsNone(self.notice("app-steam@1.service", result=result))

    def test_every_program_of_the_desktop_is_watched(self):
        self.assertIn("OnFailure=raye-memory-notice@%n.service", (HERE / "50-raye-memory-notice.conf").read_text())
        debian = HERE.parent.parent / "debian"
        paths = (debian / "raye-release-paths").read_text() + (debian / "raye-desktop.links").read_text()
        for unit in ("app-.service.d", "app-.scope.d"):
            self.assertIn("usr/lib/systemd/user/%s/50-raye-memory-notice.conf" % unit, paths)


if __name__ == "__main__":
    unittest.main()
