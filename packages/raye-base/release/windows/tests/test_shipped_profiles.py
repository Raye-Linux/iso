"""What the shipped profiles ask for at a program's first start.

    python3 -B -m unittest discover -s release/windows/tests
"""
import pathlib
import re
import unittest

PROFILES = pathlib.Path(__file__).resolve().parent.parent / "profiles"


def keys(name):
    out = {}
    for line in (PROFILES / (name + ".profile")).read_text(encoding="utf-8").splitlines():
        m = re.match(r'^([a-z]+)="(.*)"$', line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


class FlStudio(unittest.TestCase):
    def test_no_windows_service_pack_download(self):
        # winetricks takes gdiplus out of Windows 7 SP1, 1.36 GB in two
        # downloads kept in ~/.cache; FL64 never loads GDI+ (measured on
        # 2026-12-11), so its first start fetches none of it
        self.assertNotIn("gdiplus", keys("fl-studio").get("verbs", "").split())

    def test_audio_plugins_land_in_its_space(self):
        self.assertEqual(keys("vst-plugins")["space"], "fl-studio")

    def test_project_files_open_in_fl_studio(self):
        # a double-click on an .flp in Files opened "Open with" before:
        # Raye gives .flp a type and FL Studio's space takes it
        fl = keys("fl-studio")
        self.assertIn("flp", fl.get("files", "").split())
        self.assertIn("application/x-flstudio-project", fl["opens"].split(";"))
        xml = (PROFILES.parent / "raye-windows.xml").read_text()
        self.assertIn('<mime-type type="application/x-flstudio-project">', xml)
        self.assertIn('<glob pattern="*.flp"/>', xml)

    def test_detached_plugin_editors_are_the_default(self):
        self.assertIn("WINEDLLOVERRIDES=winewayland.drv=d",
                      keys("fl-studio").get("env", "").split())
        self.assertEqual(
            keys("fl-studio")["regdefaults"],
            r"HKCU\Software\Wine\Drivers|Graphics|x11;"
            r"HKCU\Software\Image-Line\FL Studio 26\General\FruityLoopsMainForm|PluginMenuDisplayMode|0;"
            r"HKCU\Software\Image-Line\FL Studio 26\General\MIDIForm|DetachPlugsBox|1",
        )
        self.assertEqual(keys("fl-studio")["striptoolbar"], "SysBtnsPanel")
        self.assertEqual(keys("fl-studio")["toolbarlabel"], "Raye - FL Studio")

    def test_sign_in_links_come_back_to_fl_studio(self):
        # FL Studio's installer registers these two schemes (HKLM): the
        # browser hands the sign-in link back through them
        opens = keys("fl-studio").get("opens", "").split(";")
        self.assertIn("x-scheme-handler/flstudio", opens)
        self.assertIn("x-scheme-handler/fl-cloud-plugins", opens)

    def test_installers_found_to_be_plugins_land_there_too(self):
        # one profile only: the runner takes the first it finds
        self.assertEqual(keys("vst-plugins").get("detect"), "plugins")
        marked = [p.stem for p in PROFILES.glob("*.profile") if 'detect="plugins"' in p.read_text()]
        self.assertEqual(marked, ["vst-plugins"])


if __name__ == "__main__":
    unittest.main()
