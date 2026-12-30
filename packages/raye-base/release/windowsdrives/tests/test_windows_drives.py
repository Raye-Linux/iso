"""Windows drives: what may open by itself.
The real thing (real NTFS volumes, real Windows) is checked in a VM."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
UUID, PART = "01D9ABCDEF012345", "11111111-2222-3333-4444-555555555555"
LINE = UUID + " " + PART
DATA = "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"


def load():
    loader = importlib.machinery.SourceFileLoader("drives", str(HERE / "raye-windows-drives"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("drives", loader))
    loader.exec_module(module)
    return module


class Keeper(unittest.TestCase):
    def setUp(self):
        self.d = load()
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.d.LISTS, self.d.SEEN, self.d.DISK = self.dir / "lists", self.dir / "seen.json", self.dir / "disk"
        (self.d.DISK / "by-partuuid").mkdir(parents=True)
        self.device = self.dir / "sdb2"
        self.device.touch()
        (self.d.DISK / "by-partuuid" / PART).symlink_to(self.device)
        self.folder = self.dir / "Games"
        self.folder.mkdir()
        self.facts = {"Block.IdType": "ntfs", "Block.IdUUID": UUID, "Block.HintSystem": True,
                      "Block.HintIgnore": False, "Partition.Type": DATA, "Partition.UUID": PART}
        self.d.describe = lambda device: self.facts
        self.d.is_admin = lambda person: person == "ana"
        self.d.stopping = lambda: False

    def opened(self, person="ana"):
        self.d.remember_once([(person, str(self.device), str(self.folder))])
        return self.d.read_list(person)

    def test_an_opened_data_drive_is_remembered_once(self):
        self.assertEqual(self.opened(), [LINE])
        self.assertEqual(self.opened(), [LINE])

    def test_a_drive_and_its_copy_are_one_line(self):
        self.d.remember_once([("ana", str(self.device), str(self.folder))] * 2)
        self.assertEqual(self.d.read_list("ana"), [LINE])

    def test_only_an_administrator(self):
        self.assertEqual(self.opened("guest"), [])

    def test_what_never_gets_in(self):
        for key, value in (("Block.HintSystem", False), ("Block.IdType", "BitLocker"), ("Block.HintIgnore", True),
                           ("Partition.Type", "de94bba4-06d1-4d40-a16a-bfd50179d6ac"), ("Partition.Type", "0x27"),
                           ("Partition.Type", "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"), ("Partition.UUID", "")):
            with self.subTest(key=key, value=value):
                old, self.facts[key] = self.facts[key], value
                self.assertEqual(self.opened(), [])
                self.facts[key] = old

    def test_no_windows_system_drive(self):
        (self.folder / "WINDOWS" / "System32").mkdir(parents=True)
        self.assertEqual(self.opened(), [])

    def test_a_windows_installed_later_leaves_the_list(self):
        self.opened()
        (self.folder / "Windows" / "System32").mkdir(parents=True)
        self.assertEqual(self.opened(), [])

    def test_an_ejected_drive_leaves_the_list(self):
        self.opened()
        self.d.remember_once([])
        self.assertEqual(self.d.read_list("ana"), [])

    def test_shutting_down_or_unplugged_is_not_ejected(self):
        self.opened()
        self.d.stopping = lambda: True
        self.d.remember_once([])
        self.assertEqual(self.d.read_list("ana"), [LINE])
        self.d.stopping = lambda: False
        self.opened()
        (self.d.DISK / "by-partuuid" / PART).unlink()
        self.d.remember_once([])
        self.assertEqual(self.d.read_list("ana"), [LINE])

    def test_reads_mountinfo(self):
        info = self.dir / "mountinfo"
        info.write_text(
            "30 1 8:18 / /run/media/ana/SSD\\040VG rw,nosuid - ntfs3 /dev/sdb2 rw\n"
            "31 1 8:19 / /mnt/files ro - ntfs3 /dev/sdb3 rw\n"
            "32 1 8:20 / /run/media/ana/Deep/er rw - ntfs3 /dev/sdb4 rw\n"
            "33 1 8:21 / /run/media/ana/Stick rw - vfat /dev/sdc1 rw\n")
        self.d.MOUNTINFO, self.d.MEDIA = str(info), "/run/media"
        self.assertEqual(self.d.opened_drives(), [("ana", "/dev/sdb2", "/run/media/ana/SSD VG")])

    def test_a_strange_label_breaks_nothing(self):
        info = self.dir / "mountinfo"
        for label in ("a\u2028b", "a\u00a0b", "a\x0bb", "a\u0085b", "a - b"):
            with self.subTest(label=label):
                info.write_text(
                    "30 1 8:18 / /run/media/ana/%s rw - ntfs3 /dev/sdb2 rw\n"
                    "31 1 8:19 / /run/media/ana/ok rw - ntfs3 /dev/sdb3 rw\n" % label.replace(" ", "\\040"))
                self.d.MOUNTINFO, self.d.MEDIA = str(info), "/run/media"
                self.assertEqual([x[2] for x in self.d.opened_drives()],
                                 ["/run/media/ana/" + label, "/run/media/ana/ok"])

    def test_a_folder_that_cannot_be_read_changes_nothing(self):
        self.folder.rmdir()
        self.assertEqual(self.opened(), [])
        self.folder.mkdir()
        self.assertEqual(self.opened(), [LINE])
        self.folder.rmdir()
        self.assertEqual(self.opened(), [LINE])

    def test_no_answer_from_udisks_is_not_an_ejection(self):
        self.opened()
        self.d.describe = lambda device: None
        self.assertEqual(self.opened(), [LINE])
        # and a real ejection afterwards still counts
        self.d.remember_once([])
        self.assertEqual(self.d.read_list("ana"), [])

    def test_a_drive_that_became_a_usb_one_stays_closed(self):
        self.facts["Block.HintSystem"] = False
        self.assertEqual(self.d.open_one(LINE), "not an internal drive now")

    def test_a_missing_drive_costs_nothing(self):
        (self.d.DISK / "by-partuuid" / PART).unlink()
        self.assertEqual(self.d.open_one(LINE), "not in this PC now")

    def test_two_drives_with_one_label_open_one_after_the_other(self):
        # /dev/disk/by-label has room for one of them only; udisks knows both
        other = "22222222-2222-3333-4444-555555555555"
        (self.d.DISK / "by-partuuid" / other).symlink_to(self.dir / "sdc2")
        (self.dir / "sdc2").touch()
        (self.d.DISK / "by-label").mkdir()
        (self.d.DISK / "by-label" / "Games").symlink_to(self.device)
        self.facts["Block.IdLabel"] = "Games"
        steps = []

        def slow(line):
            steps.append("open " + line[-1])
            time.sleep(0.2)
            steps.append("done")
            return "opened"
        self.d.open_one = slow
        self.d.read_list = lambda person: [LINE, UUID + " " + other]
        self.d.open_all()
        self.assertEqual(steps, ["open 5", "done", "open 5", "done"])

    def test_drives_with_one_label_stay_in_the_order_of_their_folders(self):
        # A opened (Games), B opened (Games1), A ejected and opened again
        other = "22222222-2222-3333-4444-555555555555"
        (self.dir / "sdc2").touch()
        (self.d.DISK / "by-partuuid" / other).symlink_to(self.dir / "sdc2")
        for n in ("Games1", "Games10"):
            (self.dir / n).mkdir()
        self.d.describe = lambda device: dict(self.facts, **{"Partition.UUID": other if device.endswith("sdc2") else PART})
        a, b = ("ana", str(self.device), str(self.folder)), ("ana", str(self.dir / "sdc2"), str(self.dir / "Games1"))
        for now in ([a], [a, b], [b], [b, a]):
            self.d.remember_once(now)
        self.assertEqual(self.d.read_list("ana"), [LINE, UUID + " " + other])
        # A came late once and got another folder: the next start puts it right
        self.d.remember_once([("ana", str(self.dir / "sdc2"), str(self.folder)),
                              ("ana", str(self.device), str(self.dir / "Games1"))])
        self.assertEqual(self.d.read_list("ana"), [LINE, UUID + " " + other])

    def test_the_tenth_drive_with_one_label_comes_after_the_second(self):
        self.assertEqual(self.d.placed(["a", "b"], "c", {"a": "/m/Games", "b": "/m/Games2", "c": "/m/Games10"}), ["a", "b", "c"])
        self.assertEqual(self.d.placed(["a", "b"], "c", {"b": "/m/Games2", "c": "/m/Games1"}), ["a", "c", "b"])

    def test_a_copy_of_a_drive_opens_neither(self):
        self.d.twins = lambda part: 2
        self.assertEqual(self.d.open_one(LINE), "two drives have this id")

    def test_a_formatted_drive_is_not_the_one_remembered(self):
        self.d.twins = lambda part: 1
        self.facts["Block.IdUUID"] = "0" * 16
        self.assertEqual(self.d.open_one(LINE), "not the drive that was opened before")

    def test_opening_never_asks_for_a_password(self):
        self.assertIn('"--no-user-interaction"', (HERE / "raye-windows-drives").read_text())


class Udisks(unittest.TestCase):
    """What busctl prints, label and all."""

    def describe(self, text):
        d, real = load(), subprocess.run
        self.addCleanup(setattr, subprocess, "run", real)
        subprocess.run = lambda cmd, **_: subprocess.CompletedProcess(cmd, 0, text if cmd[6].endswith("Block") else
                                                                      '{"type":"s","data":"t"}\n{"type":"s","data":"u"}\n', "")
        return d.describe("/dev/sdb2")

    def block(self, label):
        return "".join('{"type":"s","data":%s}\n' % x for x in ('"ntfs"', '"%s"' % UUID, '"%s"' % label, "true", "false"))

    def test_a_strange_label(self):
        for label in ("a\u2028b", "a\u0085b", "a\u2029b"):
            with self.subTest(label=label):
                self.assertEqual(self.describe(self.block(label))["Block.IdLabel"], label)

    def test_words_that_make_no_sense_are_no_answer(self):
        for text in ("{", '{"type":"s"}\n', "", self.block("x")[:40]):
            self.assertIsNone(self.describe(text))


@unittest.skipUnless(shutil.which("node"), "node runs the polkit rule")
class Rule(unittest.TestCase):
    def ask(self, known=True, **change):
        case = {"id": "org.freedesktop.udisks2.filesystem-mount-system", "local": True, "active": True,
                "sudo": True, "user": "ana", "id.type": "ntfs", "id.uuid": UUID, "partition.uuid": PART}
        case.update(change)
        js = """let rule; const c = %s;
global.polkit = { addRule: f => rule = f, Result: { YES: "yes", NOT_HANDLED: "password" },
  spawn: a => { if (!%s || a[3] !== "%s" || a[4] !== "/var/lib/raye/windows-drives/ana") throw 1; } };
require("vm").runInThisContext(require("fs").readFileSync("%s", "utf8"));
console.log(rule({ id: c.id, lookup: k => c[k] },
  { local: c.local, active: c.active, user: c.user, isInGroup: g => g === "sudo" && c.sudo }));""" % (
            json.dumps(case), json.dumps(known), LINE, HERE / "50-raye-windows-drives.rules")
        return subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout.strip()

    def test_a_remembered_drive_needs_no_password(self):
        self.assertEqual(self.ask(), "yes")

    def test_everything_else_does(self):
        for change in ({"known": False}, {"local": False}, {"active": False}, {"sudo": False},
                       {"id.type": "ext4"}, {"id.uuid": ""}, {"partition.uuid": None}, {"user": "../ana"},
                       {"id.uuid": UUID + "\n"},
                       {"id": "org.freedesktop.udisks2.filesystem-mount-other-user"}):
            with self.subTest(change=change):
                self.assertEqual(self.ask(**change), "password")


if __name__ == "__main__":
    unittest.main()
