# SPDX-License-Identifier: GPL-3.0-or-later
"""The Windows runner owns double-clicks for VST3 and CLAP plugin files."""
import configparser
import pathlib
import unittest
import xml.etree.ElementTree as ET

WINDOWS = pathlib.Path(__file__).resolve().parent.parent


class PluginFileTypes(unittest.TestCase):
    def test_vst3_and_clap_open_with_the_windows_runner(self):
        types = ET.parse(WINDOWS / "raye-windows.xml").getroot()
        namespace = "{http://www.freedesktop.org/standards/shared-mime-info}"
        globs = {
            entry.attrib["type"]: {
                glob.attrib["pattern"] for glob in entry.findall(namespace + "glob")
            }
            for entry in types.findall(namespace + "mime-type")
        }
        associations = configparser.ConfigParser(interpolation=None)
        associations.read(WINDOWS / "mimeapps.list", encoding="utf-8")
        application = configparser.ConfigParser(interpolation=None)
        application.read(WINDOWS / "raye-run-windows.desktop", encoding="utf-8")

        for mime, pattern in (
            ("application/x-raye-vst3", "*.vst3"),
            ("application/x-raye-clap", "*.clap"),
        ):
            with self.subTest(mime=mime):
                self.assertIn(pattern, globs[mime])
                self.assertEqual(
                    associations["Default Applications"][mime],
                    "raye-run-windows.desktop",
                )
                self.assertIn(mime, application["Desktop Entry"]["MimeType"].split(";"))
        self.assertEqual(
            associations["Default Applications"]["application/x-msdownload"],
            "raye-run-windows.desktop",
        )
        self.assertIn(
            "application/x-msdownload",
            application["Desktop Entry"]["MimeType"].split(";"),
        )


if __name__ == "__main__":
    unittest.main()
