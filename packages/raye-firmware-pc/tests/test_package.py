"""The stand-in only covers firmware no PC can use, and keeps the files a PC can."""
import pathlib
import re
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
CONTROL = (HERE / "debian/control").read_text()
MODEMS = ("qcom/sdx61/foxconn/prog_firehose_lite.elf.zst", "qcom/sdx35/foxconn/xbl_s_devprg_ns.melf.zst")


class Package(unittest.TestCase):
    def test_it_stands_in_for_these_four_and_no_other(self):
        provides = re.search(r"^Provides:(.*?)^#", CONTROL, re.S | re.M)[1]
        self.assertEqual({p.strip() for p in provides.split(",")},
                         {"linux-firmware-marvell-prestera", "linux-firmware-mellanox-spectrum",
                          "linux-firmware-qualcomm-graphics", "linux-firmware-qualcomm-misc"})

    def test_foxconn_modems_keep_their_files(self):
        found = {str(p.relative_to(HERE / "firmware")) for p in (HERE / "firmware").rglob("*") if p.is_file()}
        self.assertEqual(found, set(MODEMS))
        for name in MODEMS:
            self.assertEqual((HERE / "firmware" / name).read_bytes()[:4], b"\x28\xb5\x2f\xfd")

    def test_the_licence_travels_with_them(self):
        self.assertIn("Qualcomm", (HERE / "debian/copyright").read_text())
        self.assertIn("NOTICE.qcom", (HERE / "debian/docs").read_text())


if __name__ == "__main__":
    unittest.main()
