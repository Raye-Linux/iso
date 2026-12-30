"""mount.ntfs3: a Windows drive that Windows did not close is never written to.
The real thing (real NTFS volumes, a real Windows) is checked in a VM."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


class Guard(unittest.TestCase):
    """mount.ntfs3 with a pretend probe and a pretend mount."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.guard = HERE / "mount.ntfs3"
        self.run_dir, self.log = self.dir / "run", self.dir / "log"

    def tool(self, name, body):
        f = self.dir / name
        f.write_text("#!/bin/sh\n" + body)
        f.chmod(0o755)

    def mount(self, probe, options="uhelper=udisks2,nodev,nosuid,uid=1000", mount_rc=0, info="Volume Flags: 0x0000",
              opened="", device="/dev/sdx9", before=(), label="Games"):
        # each stand-in answers only the exact question, like the real tools
        real = os.path.realpath(device)
        self.tool("ntfs-3g.probe", 'echo probe >>%s\n[ "$1 $2 $#" = "--readwrite %s 2" ] || exit 0\nexit %d\n' % (self.log, real, probe))
        # the kernel refuses to write, never to read
        self.tool("mount", 'echo "mount $*" >>%s\ncase "$*" in *" ro "*) exit 0 ;; esac\nexit %d\n' % (self.log, mount_rc))
        # a dirty volume gets no answer without -f; without -m, no flags at all
        self.tool("ntfsinfo", 'case "%s: $*" in *DIRTY*-f*) ;; *DIRTY*) exit 1 ;; esac\n[ "$*" = "-f -m %s" ] || exit 1\n'
                              'printf "\\tVolume Name: %%s\\n\\t%%s\\n" "%s" "%s"\n' % (info, real, label, info))
        self.tool("sleep", "echo sleep >>%s\n" % self.log)
        self.log.write_text("")
        if not (self.dir / "id").exists():
            self.tool("id", "echo 0\n")
        env = {"RAYE_DRIVES_PATH": "%s:/usr/bin:/bin" % self.dir, "RAYE_DRIVES_RUN": str(self.run_dir)}
        self.tool("findmnt", '[ "$*" = "-nr -t ntfs3 -S %s -o FS-OPTIONS" ] || { echo rw; exit 0; }\nprintf "%%s" "%s"\n' % (real, opened))
        done = subprocess.run(["sh", str(self.guard), device, "/folder", *before, "-o", options],
                              env=env, capture_output=True, text=True)
        self.said = done.stderr
        note = self.run_dir / "sdx9"
        return done.returncode, self.log.read_text(), note.read_text().strip() if note.exists() else None

    def test_a_closed_drive_opens_as_before(self):
        rc, log, note = self.mount(0)
        self.assertEqual((rc, note), (0, None))
        self.assertIn("mount -i -t ntfs3 -o uhelper=udisks2,nodev,nosuid,uid=1000 -- /dev/sdx9 /folder", log)

    def test_files_gets_a_reason_and_nothing_is_mounted(self):
        for code, word in ((14, "hibernated"), (15, "unclean"), (13, "dirty"), (12, "unreadable"), (16, "unreadable"), (127, "unreadable")):
            rc, log, note = self.mount(code)
            self.assertNotEqual(rc, 0)
            self.assertEqual(note, word)
            self.assertNotIn("mount -i", log)

    def test_an_fstab_line_opens_read_only(self):
        for code in (13, 14, 15, 127):
            rc, log, _ = self.mount(code, "rw,uid=1000")
            self.assertEqual(rc, 0)
            self.assertIn("-o rw,uid=1000 -o ro --", log)

    def test_the_dirty_mark_is_told_and_never_forced(self):
        rc, log, note = self.mount(0, mount_rc=32, info="Volume Flags: 0x0181 DIRTY")
        self.assertEqual((rc, note), (32, "dirty"))
        # the driver empties the journal before it refuses, so it is not asked
        self.assertNotIn("mount -i", log)
        self.assertNotIn("force", log)

    def test_an_fstab_line_with_the_dirty_mark_opens_read_only(self):
        rc, log, _ = self.mount(0, "rw", mount_rc=32, info="Volume Flags: 0x0181 DIRTY")
        self.assertEqual(rc, 0)
        self.assertEqual([line for line in log.splitlines() if line.startswith("mount")],
                         ["mount -i -t ntfs3 -o rw -o ro -- /dev/sdx9 /folder"])

    def test_no_word_about_the_mark_is_not_a_yes(self):
        rc, log, note = self.mount(0, info="")
        self.assertEqual((rc, note), (32, "unreadable"))
        self.assertNotIn("mount -i", log)

    def test_another_failure_gives_no_reason(self):
        self.assertEqual(self.mount(0, mount_rc=32)[2], None)

    def test_an_old_reason_goes_away(self):
        self.mount(14)
        self.assertEqual(self.mount(0)[2], None)

    def test_read_only_needs_no_question(self):
        rc, log, _ = self.mount(14, "ro,uid=1000")
        self.assertEqual(rc, 0)
        self.assertNotIn("probe", log)
        self.assertTrue(log.endswith("-o ro,uid=1000 -o ro -- /dev/sdx9 /folder\n"), log)

    def test_the_last_of_ro_and_rw_counts(self):
        rc, log, _ = self.mount(14, "ro,rw,uid=1000")
        self.assertIn("probe", log)
        self.assertTrue(log.splitlines()[-1].endswith("-o ro -- /dev/sdx9 /folder"), log)

    def test_the_short_options_of_mount_are_passed_on(self):
        _, log, _ = self.mount(0, "rw", before=("-s", "-n", "-v", "-N", "/proc/1/ns/mnt"))
        self.assertIn("mount -i -t ntfs3 -s -n -v -N /proc/1/ns/mnt -o rw -- /dev/sdx9 /folder", log)

    def test_the_drive_that_was_asked_is_the_one_that_opens(self):
        # a /dev/disk/by-* link may point elsewhere a moment later
        (self.dir / "sdz1").touch()
        (self.dir / "by-label").symlink_to(self.dir / "sdz1")
        _, log, _ = self.mount(0, "rw", device=str(self.dir / "by-label"))
        self.assertIn("-- %s /folder" % (self.dir / "sdz1"), log)

    def test_strange_words_are_never_run(self):
        self.mount(0, "rw,x=$(touch %s/ran);touch %s/ran" % (self.dir, self.dir), device="/dev/a b;touch %s/ran" % self.dir)
        self.assertFalse((self.dir / "ran").exists())

    def test_a_drive_already_open_for_writing_is_not_asked_again(self):
        for options in ("rw", "remount,noatime"):
            rc, log, note = self.mount(19, options, opened="rw,uid=0")
            self.assertEqual((rc, note), (0, None))
            self.assertIn("mount -i -t ntfs3 -o %s --" % options, log)

    def test_a_drive_open_read_only_does_not_turn_to_writing(self):
        rc, log, _ = self.mount(0, "remount,rw", opened="ro,uid=0")
        self.assertEqual((rc, log), (32, ""))
        self.assertIn("umount", self.said)
        rc, log, _ = self.mount(0, "remount,ro", opened="ro,uid=0")
        self.assertEqual(rc, 0)

    def test_the_mark_is_asked_before_the_probe(self):
        # ntfs-3g.probe may tidy a volume that is not hibernated
        for options in ("rw", "uhelper=udisks2"):
            _, log, note = self.mount(0, options, info="Volume Flags: 0x0181 DIRTY")
            self.assertEqual(note, "dirty")
            self.assertNotIn("probe", log)

    def test_a_second_fstab_line_never_stops_the_start(self):
        rc, log, _ = self.mount(0, "rw,uid=1000", opened="ro,uid=0")
        self.assertEqual((rc, log), (0, "mount -i -t ntfs3 -o rw,uid=1000 -o ro -- /dev/sdx9 /folder\n"))
        rc, log, _ = self.mount(0, "uhelper=udisks2", opened="ro,uid=0")
        self.assertEqual((rc, log), (32, ""))

    def test_no_clear_answer_is_asked_again(self):
        # somebody else may be asking at the same moment
        rc, log, note = self.mount(19)
        self.assertEqual((rc, note, log.count("probe")), (32, "unreadable", 3))
        _, log, _ = self.mount(14)
        self.assertEqual(log.count("probe"), 1)

    def test_a_label_is_not_the_mark(self):
        rc, _, note = self.mount(0, label="Volume Flags: DIRTY")
        self.assertEqual((rc, note), (0, None))

    def test_a_person_with_a_user_line_in_fstab_is_told_who_can(self):
        # mount gives up its rights before it calls this file
        self.tool("id", "echo 1000\n")
        rc, log, note = self.mount(0, "rw,user")
        self.assertEqual((rc, note, log), (1, None, ""))
        self.assertIn("root", self.said)

    def damaged(self, lines):
        self.guard = self.dir / "damaged"
        self.guard.write_text("".join(lines))

    def test_a_damaged_guard_never_writes_and_never_stops_the_start(self):
        whole = (HERE / "mount.ntfs3").read_text().splitlines(True)
        net = next(n for n, line in enumerate(whole) if line.endswith("' EXIT\n")) + 1
        for n in range(1, len(whole)):
            for rest in ([], ["if then fi (\n"], ["echo $not_set\n"]):
                self.damaged(whole[:n] + rest)
                with self.subTest(lines=n, then=rest):
                    rc, log, _ = self.mount(14, "rw,uid=1000")
                    mounts = [x for x in log.splitlines() if x.startswith("mount")]
                    self.assertEqual([x for x in mounts if " -o ro -- " not in x], [])
                    if n >= net:
                        self.assertEqual((rc, mounts), (0, ["mount -i -t ntfs3 -o rw,uid=1000 -o ro -- /dev/sdx9 /folder"]))
                        rc, log, _ = self.mount(14)
                        self.assertNotEqual(rc, 0)
                        self.assertNotIn("mount -i", log)

    def test_a_no_stays_a_no(self):
        # the net for a damaged file must not open what the file refused
        rc, log, _ = self.mount(0, "remount,rw", opened="ro,uid=0")
        self.assertEqual((rc, log), (32, ""))
        self.tool("id", "echo 1000\n")
        self.assertEqual(self.mount(0, "rw,user")[:2], (1, ""))

    def test_no_repair_tool_is_ever_called(self):
        code = "\n".join(x for x in (HERE / "mount.ntfs3").read_text().splitlines() if not x.startswith("#"))
        for word in ("ntfsfix", "remove_hiberfile", "recover", "force"):
            self.assertNotIn(word, code)


if __name__ == "__main__":
    unittest.main()
