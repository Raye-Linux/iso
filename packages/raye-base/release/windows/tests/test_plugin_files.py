# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-run-windows on a plugin file with no installer: copied into the
DAW's space, where FL Studio looks.

    python3 -I -m unittest discover -s release/windows/tests
"""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

RUN = pathlib.Path(__file__).resolve().parent.parent / "raye-run-windows"


class PluginFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="plugin-files-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "profiles").mkdir()
        (self.tmp / "profiles" / "plugins.profile").write_text('space="studio"\ndetect="plugins"\n')
        self.pf = self.tmp / "data/raye/windows/studio/drive_c/Program Files"

    def run_it(self, path, rc=0):
        r = subprocess.run(["sh", str(RUN), str(path)], capture_output=True, text=True, timeout=30,
                           env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(self.tmp),
                                "XDG_DATA_HOME": str(self.tmp / "data"),
                                "RAYE_WINDOWS_PROFILES_PATH": str(self.tmp / "profiles")})
        self.assertEqual(r.returncode, rc, r.stderr)
        return r

    def test_each_kind_goes_to_its_folder(self):
        self.pf.mkdir(parents=True)
        dll = self.tmp / "Synth x64.DLL"
        dll.write_bytes(b"MZ")
        clap = self.tmp / "Synth.clap"
        clap.write_bytes(b"MZ")
        bundle = self.tmp / "Synth.vst3" / "Contents" / "x86_64-win"
        bundle.mkdir(parents=True)
        (bundle / "Synth.vst3").write_bytes(b"MZ")
        out = self.run_it(dll).stdout
        self.assertIn(r"is in C:\Program Files\VstPlugins", out)
        self.run_it(clap)
        self.run_it(self.tmp / "Synth.vst3")
        self.assertTrue((self.pf / "VstPlugins" / "Synth x64.DLL").is_file())
        self.assertTrue((self.pf / "Common Files/CLAP/Synth.clap").is_file())
        self.assertTrue((self.pf / "Common Files/VST3/Synth.vst3/Contents/x86_64-win/Synth.vst3").is_file())

    def test_a_folder_an_installer_made_is_used_whatever_its_case(self):
        # Windows paths ignore case, Linux folders do not: a second
        # "VstPlugins" beside an installer's "VSTPlugins" would hide one of
        # them from FL Studio
        (self.pf / "VSTPlugins").mkdir(parents=True)
        (self.pf / "common files" / "vst3").mkdir(parents=True)
        dll = self.tmp / "Synth.dll"
        dll.write_bytes(b"MZ")
        bundle = self.tmp / "Synth.vst3"
        bundle.mkdir()
        out = self.run_it(dll).stdout
        self.run_it(bundle)
        self.assertIn(r"is in C:\Program Files\VSTPlugins", out)
        self.assertTrue((self.pf / "VSTPlugins" / "Synth.dll").is_file())
        self.assertTrue((self.pf / "common files" / "vst3" / "Synth.vst3").is_dir())
        self.assertEqual(sorted(p.name for p in self.pf.iterdir()), ["VSTPlugins", "common files"])

    def test_no_daw_space_yet_copies_nothing(self):
        dll = self.tmp / "Synth.dll"
        dll.write_bytes(b"MZ")
        self.assertIn("Install FL Studio first", self.run_it(dll, rc=3).stderr)
        self.assertFalse((self.tmp / "data").exists())


if __name__ == "__main__":
    unittest.main()
