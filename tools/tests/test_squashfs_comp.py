# SPDX-License-Identifier: GPL-3.0-or-later
"""The live image must decompress fast enough to boot.

    python3 -I -B -m unittest discover -s tools/tests

The 2.0 build packed the squashfs with xz (1 MiB blocks). The live system
reads it at about 80 MB/s with the CPU spent in the kernel, and the first
boot to the desktop took more than five minutes on two cores. zstd reads
many times faster and its level 22 stays close to xz in size.
"""
import re
import unittest
from pathlib import Path

BUILD = Path(__file__).resolve().parents[2] / "build.sh"


class SquashfsCompression(unittest.TestCase):
    def default_comp(self):
        m = re.search(r"\$\{SQUASHFS_COMP:-([^}]*)\}", BUILD.read_text())
        self.assertIsNotNone(m, "build.sh has no SQUASHFS_COMP default")
        return m.group(1).split()

    def test_default_is_zstd(self):
        args = self.default_comp()
        self.assertEqual(args[args.index("-comp") + 1], "zstd")

    def test_default_compresses_hard(self):
        args = self.default_comp()
        self.assertGreaterEqual(int(args[args.index("-Xcompression-level") + 1]), 19)


if __name__ == "__main__":
    unittest.main()
