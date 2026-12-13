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


if __name__ == "__main__":
    unittest.main()
