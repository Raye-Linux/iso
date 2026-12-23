# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for raye-windows-plugin-kind: whether an installer puts in an
audio plugin, from its name, its version details and the folders it names.

    python3 -I -m unittest discover -s release/windows/tests
"""
import pathlib
import shutil
import random
import subprocess
import tempfile
import unittest

TOOL = pathlib.Path(__file__).resolve().parent.parent / "raye-windows-plugin-kind"


def version_details(**fields):
    """the strings a Windows VERSIONINFO keeps, as Windows lays them out"""
    out = b""
    for key, value in fields.items():
        out += key.encode("utf-16-le") + b"\x00\x00" * 2 + value.encode("utf-16-le") + b"\x00\x00"
    return out


class PluginKind(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="plugin-kind-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def kind(self, name, data=b"MZ"):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        r = subprocess.run([str(TOOL), str(path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_maker_in_the_file_name(self):
        self.assertEqual(self.kind("Cableguys-ShaperBox-3.5.1-setup.exe"), "yes")
        self.assertEqual(self.kind("FabFilter Pro-Q 4 x64 Setup.exe"), "yes")
        self.assertEqual(self.kind("setup-a-o-m-total-bundle.exe"), "yes")
        self.assertEqual(self.kind("Install_Xfer_OTT_137.exe"), "yes")
        self.assertEqual(self.kind("DADALIFE_Sausage_Fattener_1.4.1.exe"), "yes")
        self.assertEqual(self.kind("Antares Auto-Tune bundle.exe"), "yes")
        self.assertEqual(self.kind("Roland ZENOLOGY Pro v2.0.7.exe"), "yes")

    def test_maker_or_format_in_an_enclosing_folder(self):
        # unzipped plugin archives often carry a plain Setup.exe or a
        # companion runtime / licence tool in a subfolder
        self.assertEqual(self.kind("SoundToys.v5.0.1.Win/Setup.exe"), "yes")
        self.assertEqual(self.kind("AOM Total Bundle v1.18.9/Runtime/RuntimeSetup.exe"), "yes")
        self.assertEqual(self.kind("Reaktor 6 Windows/data/OFFLINE/mFileBag/bag/vcredist_x64.exe"), "yes")
        self.assertEqual(self.kind("FreeSynth_VST3_Win64/Setup.exe"), "yes")
        # a folder above Downloads never makes a plain setup a plugin
        self.assertEqual(self.kind("FabFilter/Downloads/ChromeSetup.exe",
                                   b"MZ$PLUGINSDIR\\nsExec.dll"), "no")

    def test_maker_in_the_version_details(self):
        # Cytomic's setup says nothing of itself in its name
        data = b"MZ\x90\x00" + b"\x00" * 300 + version_details(
            CompanyName="Cytomic", FileDescription="The Glue Setup", ProductName="The Glue")
        self.assertEqual(self.kind("setup-the-glue-v1-7-10.exe", data), "yes")

    def test_managers_and_libraries_count_as_plugins(self):
        self.assertEqual(self.kind("Native Access.exe"), "yes")
        details = version_details(CompanyName="PACE Anti-Piracy, Inc.", ProductName="iLok License Manager")
        self.assertEqual(self.kind("LicenseSupportInstallerWin64.exe", b"MZ" + details), "yes")
        self.assertEqual(self.kind("eLicenserControlSetup.exe",
                                   b"MZ" + version_details(ProductName="eLicenser Control")), "yes")
        self.assertEqual(self.kind("Kontakt 8 Installer.exe"), "yes")

    def big(self, name, at):
        """a sparse 600 MB setup naming a plugin folder at offset AT"""
        path = self.tmp / name
        with open(path, "wb") as f:
            f.write(b"MZ")
            f.seek(at)
            f.write("Common Files\\VST3".encode("utf-16-le"))
            f.truncate(600 << 20)
        return path

    def timed(self, path):
        import time
        t = time.monotonic()
        r = subprocess.run([str(TOOL), str(path)], capture_output=True, text=True, timeout=120)
        return r.stdout.strip(), time.monotonic() - t

    def test_a_big_setup_is_answered_at_once(self):
        # a 600 MB setup of anything else must not hold its double-click
        # for a minute: folders are named in the first part of a setup
        kind, took = self.timed(self.big("game-setup.exe", 590 << 20))
        self.assertEqual(kind, "no")
        self.assertLess(took, 8)

    def test_a_folder_named_early_in_a_big_setup_is_still_seen(self):
        kind, _ = self.timed(self.big("free-thing-setup.exe", 10 << 20))
        self.assertEqual(kind, "maybe")

    def test_a_plugin_format_in_the_details(self):
        data = b"MZ" + version_details(ProductName="Some Synth VST3")
        self.assertEqual(self.kind("installer.exe", data), "yes")

    def test_plugin_folders_inside_are_only_a_maybe(self):
        # a DAW's own setup names the same folders
        self.assertEqual(self.kind("setup.exe", b"MZ..C:\\Program Files\\Common Files\\VST3\\.."), "maybe")
        self.assertEqual(self.kind("setup.exe", b"MZ" + "{commoncf64}\\CLAP".encode("utf-16-le")
                                   + "Common Files\\CLAP".encode("utf-16-le")), "maybe")
        self.assertEqual(self.kind("setup.exe", b"MZ..VstPlugins.."), "maybe")

    def test_words_plugins_go_by_are_a_maybe(self):
        self.assertEqual(self.kind("setup-mikron-bundle-v1-1-2.exe"), "maybe")
        self.assertEqual(self.kind("SuperReverb_Setup.exe"), "no")
        self.assertEqual(self.kind("super-reverb-setup.exe"), "maybe")

    def test_an_msi_keeps_its_maker_in_its_tables(self):
        self.assertEqual(self.kind("installer_x64.msi", b"\xd0\xcf\x11\xe0..ManufacturerTAL Software GmbH.."),
                         "yes")
        self.assertEqual(self.kind("tool.msi", b"\xd0\xcf\x11\xe0..ManufacturerContoso.."), "no")

    def test_the_packed_files_of_an_msi_say_nothing(self):
        packed = random.Random(1).randbytes(4 << 20)
        self.assertEqual(self.kind("virtualdj.msi", b"\xd0\xcf\x11\xe0" + packed + b"..ManufacturerContoso Limited.."),
                         "no")
        self.assertEqual(self.kind("other.msi", b"\xd0\xcf\x11\xe0" + packed + b"..ManufacturerTAL Software GmbH.."),
                         "yes")

    def test_an_msi_with_its_tables_at_the_end(self):
        packed = bytes(70 << 20)
        self.assertEqual(self.kind("big.msi", b"\xd0\xcf\x11\xe0" + packed + b"..ManufacturerTAL Software GmbH.."), "yes")
        self.assertEqual(self.kind("big2.msi", b"\xd0\xcf\x11\xe0" + packed + b"..ManufacturerContoso Limited.."), "no")

    def test_other_programs_are_no(self):
        self.assertEqual(self.kind("npp.8.7.Installer.x64.exe",
                                   b"MZ" + version_details(CompanyName="Don HO", ProductName="Notepad++")), "no")
        self.assertEqual(self.kind("ChromeSetup.exe", b"MZ$PLUGINSDIR\\nsExec.dll"), "no")
        # a maker's name inside some other word is not that maker
        self.assertEqual(self.kind("dawnstar-setup.exe"), "no")

    def test_an_empty_or_unreadable_file_is_no(self):
        self.assertEqual(self.kind("empty.exe", b""), "no")
        r = subprocess.run([str(TOOL), str(self.tmp / "missing.exe")], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "no")


if __name__ == "__main__":
    unittest.main()
