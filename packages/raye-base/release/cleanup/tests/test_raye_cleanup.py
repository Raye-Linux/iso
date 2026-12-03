# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "raye-cleanup"
DAY = 86400


class TestCleanup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archives = self.root / "var/cache/apt/archives"
        self.deb = self.write(self.archives / "package.deb")
        self.state = self.root / "var/lib/raye-update/state.json"

    def write(self, path, age=0, data="x"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)
        when = time.time() - age * DAY
        os.utime(path, (when, when))
        return path

    def cleanup(self, *args, flatpak=None):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True,
                                text=True, timeout=10, env=dict(os.environ,
                                    RAYE_CLEANUP_ROOT=str(self.root),
                                    RAYE_FLATPAK=str(flatpak or self.root / "absent")))
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def caches(self):
        uid = os.getuid() or 1000
        self.write(self.root / "etc/passwd", data=f"me:x:{uid}:{os.getgid()}::/home/me:/bin/bash\n")
        home = self.root / "home/me"
        thumbs = home / ".cache/thumbnails"
        cores = self.root / "var/lib/systemd/coredump"
        old = [self.write(cores / "core.old", 8), self.write(thumbs / "normal/old.png", 91)]
        recent = [self.write(cores / "core.new", 6), self.write(thumbs / "normal/new.png", 89),
                  self.write(thumbs / "normal/seen.png", 100)]
        os.utime(recent[-1], (time.time(), recent[-1].stat().st_mtime))
        if os.getuid() == 0:
            for directory in (home, home / ".cache", thumbs):
                os.chown(directory, uid, os.getgid())
        return old, recent

    def test_recent_files_and_links_survive(self):
        old, recent = self.caches()
        outside = self.write(self.root / "outside/victim.deb", 400)
        links = [self.archives / "link.deb", old[0].parent / "link", old[1].parent / "link.png"]
        for link in links:
            link.symlink_to(outside)
        linked_dir = old[1].parent / "outside"
        linked_dir.symlink_to(outside.parent)
        self.assertEqual(len(self.cleanup().splitlines()), 1)
        for path in old:
            self.assertFalse(path.exists(), path)
        for path in [*recent, outside, *links, linked_dir]:
            self.assertTrue(path.exists(), path)

    def test_report_deletes_nothing(self):
        old, recent = self.caches()
        runtime = self.write(self.root / "flatpak.runtime")
        flatpak = self.write(self.root / "flatpak", data="""#!/bin/sh
case "$*" in
  "list --system --runtime --columns=ref,size")
    printf 'org.test.Platform/x86_64/1\\t2 MB\\n' ;;
  "uninstall --unused --system")
    printf '1.\\torg.test.Platform\\t1\\tr\\n'
    read -r answer
    [ "$answer" = n ] || rm "$0.runtime" ;;
  *) rm "$0.runtime" ;;
esac
""")
        flatpak.chmod(0o755)
        for flag in ("--report", "--dry-run"):
            output = self.cleanup(flag, flatpak=flatpak)
            for item in ("apt", "coredumps", "thumbnails"):
                self.assertIn(f"size\t{item}\t1\t1", output)
            self.assertIn("size\tflatpak\t2000000\t1", output)
            for path in [self.deb, *old, *recent, runtime]:
                self.assertTrue(path.exists(), path)

    def test_apt_cache_kept_for_update(self):
        for phase, pending in (("ready", []), ("armed", []), ("downloading", []),
                               ("installing", []), ("error", []), ("idle", ["firefox"])):
            with self.subTest(phase=phase, pending=pending):
                self.write(self.state, data=json.dumps(dict(phase=phase, pending=pending)))
                self.assertIn("apt=kept", self.cleanup())
                self.assertTrue(self.deb.exists())

    def test_apt_cache_kept_for_offline_update(self):
        (self.root / "system-update").symlink_to("missing")
        self.assertIn("apt=kept", self.cleanup())
        self.assertTrue(self.deb.exists())

    def test_apt_cache_kept_for_unreadable_state(self):
        self.write(self.state, data="{not json")
        self.assertIn("apt=kept", self.cleanup())
        self.assertTrue(self.deb.exists())


class TestScan(unittest.TestCase):
    def test_file_gone_during_scan_is_skipped(self):
        import runpy
        scan = runpy.run_path(str(SCRIPT), run_name="lib")["scan"]
        with tempfile.TemporaryDirectory() as d:
            Path(d, "old").write_text("xy")
            fd = os.open(d, os.O_RDONLY)
            try:
                self.assertEqual(scan(fd, ["gone", "old"], True, lambda *_: True), (2, 1))
            finally:
                os.close(fd)
            self.assertFalse(Path(d, "old").exists())
