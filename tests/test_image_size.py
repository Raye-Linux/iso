"""The size check of a release, and the stronger compression of the live start file."""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
CHECK, PACK = HERE / "tools/image-size", HERE / "tools/initrd-repack"
BUILD = (HERE / "build.sh").read_text()


class SizeCheck(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.budget = self.dir / "b.json"
        self.budget.write_text(json.dumps({"release": "1", "iso": 1000, "installed": 5000, "reasons": {}}))

    def run_check(self, iso, installed, *more):
        r = subprocess.run([sys.executable, CHECK, "--budget", self.budget, "--iso-bytes", str(iso),
                            "--installed-bytes", str(installed), *more], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_two_percent_is_allowed(self):
        self.assertEqual(self.run_check(1020, 5100)[0], 0)

    def test_a_bigger_iso_fails(self):
        code, out = self.run_check(1021, 5000)
        self.assertEqual(code, 1)
        self.assertIn("ISO", out)

    def test_a_bigger_installed_system_fails(self):
        code, out = self.run_check(1000, 5101)
        self.assertEqual(code, 1)
        self.assertIn("installed", out)

    def test_a_written_reason_for_this_release_lets_it_pass(self):
        b = json.loads(self.budget.read_text())
        b["reasons"]["2"] = "the Raye kernel for Broadcom Wi-Fi"
        self.budget.write_text(json.dumps(b))
        self.assertEqual(self.run_check(2000, 9000, "--release", "2")[0], 0)
        self.assertEqual(self.run_check(2000, 9000, "--release", "3")[0], 1)
        b["reasons"]["2"] = "  "
        self.budget.write_text(json.dumps(b))
        self.assertEqual(self.run_check(2000, 9000, "--release", "2")[0], 1)

    def test_the_real_budget_is_readable(self):
        b = json.loads((HERE / "tools/image-size.json").read_text())
        self.assertGreater(b["iso"], 10**9)
        self.assertGreater(b["installed"], b["iso"])


@unittest.skipUnless(shutil.which("cpio") and shutil.which("zstd"), "cpio and zstd needed")
class Repack(unittest.TestCase):
    def cpio(self, d, name, data):
        (d / name).write_bytes(data)
        return subprocess.run(["cpio", "-o", "-H", "newc", "--quiet"], input=name.encode() + b"\n",
                              cwd=d, capture_output=True, check=True).stdout

    def test_early_parts_stay_and_the_main_part_is_the_same(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t)
            early = self.cpio(d, "microcode", b"GenuineIntel" * 50)
            main = self.cpio(d, "init", b"#!/bin/sh\necho hello\n" * 4000)
            small = subprocess.run(["zstd", "-1", "-c"], input=main, capture_output=True, check=True).stdout
            (d / "initrd").write_bytes(early + small)
            subprocess.run([sys.executable, PACK, d / "initrd", d / "out"], check=True)
            out = (d / "out").read_bytes()
            self.assertTrue(out.startswith(early))
            self.assertLessEqual(len(out), len(early + small))
            back = subprocess.run(["zstd", "-dc"], input=out[len(early):], capture_output=True, check=True).stdout
            self.assertEqual(back, main)

    def test_an_unknown_start_file_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            d = pathlib.Path(t)
            (d / "initrd").write_bytes(b"not an initrd at all" * 10)
            r = subprocess.run([sys.executable, PACK, d / "initrd", d / "out"], capture_output=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertFalse((d / "out").exists())


class Build(unittest.TestCase):
    def test_new_installs_leave_out_what_a_pc_does_not_use(self):
        names = set((HERE / "config/live.list").read_text().split("\n"))
        for p in ("raye-firmware-pc", "raye-proton-on-demand", "linux-image-generic-hwe-26.04"):
            self.assertIn(p, names)
        for p in ("raye-proton", "linux-firmware-qualcomm-misc", "linux-headers-generic-hwe-26.04"):
            self.assertRegex(BUILD, r"(?m)^LEFT_OUT=.*\b%s\b" % re.escape(p))

    def test_the_firmware_stand_in_is_built_with_the_image(self):
        self.assertRegex(BUILD, r'for dir in [^\n]*"\$here/packages/raye-firmware-pc"')

    def test_the_start_file_is_on_the_iso_once(self):
        self.assertIn("-wildcards -e 'boot/initrd.img-*'", BUILD)
        self.assertIn("--exclude='initrd.img-*'", BUILD)
        self.assertIn("tools/initrd-repack", BUILD)

    def test_the_release_checks_the_size(self):
        self.assertIn("tools/image-size", BUILD)


if __name__ == "__main__":
    unittest.main()
