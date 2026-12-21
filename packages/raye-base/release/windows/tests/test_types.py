#!/usr/bin/env python3
"""Every file type Raye names says it in all the languages it offers."""
import pathlib
import unittest
import xml.etree.ElementTree as ET

XML = pathlib.Path(__file__).resolve().parent.parent / "raye-windows.xml"
NS = "{http://www.freedesktop.org/standards/shared-mime-info}"
LANG = "{http://www.w3.org/XML/1998/namespace}lang"


class Types(unittest.TestCase):
    def test_every_comment_has_every_language(self):
        for kind in ET.parse(XML).getroot().iter(NS + "mime-type"):
            with self.subTest(kind.get("type")):
                said = [c.get(LANG, "en") for c in kind.findall(NS + "comment")]
                self.assertEqual(sorted(said), sorted(["en", "fr", "de", "es", "hu", "it", "pt_BR", "ru", "uk"]))


if __name__ == "__main__":
    unittest.main()
