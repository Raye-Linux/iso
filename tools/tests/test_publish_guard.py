# SPDX-License-Identifier: GPL-3.0-or-later
"""The public apt tree carries packages and nothing else.

The owner's rule: the packages may be public, the ISO not. These tests go
red when an image (under any name), secret key material, or an unsigned
or wrongly signed Release would reach the tree that publish-github pushes
to a public repo. Needs dpkg-deb, apt-ftparchive, gpg and gpgv.

    PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tools/tests
"""
import importlib.machinery
import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import raye_publish as rp  # noqa: E402
from testkey import make_test_key  # noqa: E402
from test_publish_repo import make_deb, missing  # noqa: E402


def load(name, file):
    loader = importlib.machinery.SourceFileLoader(name, str(TOOLS / file))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


pr = load("publish_repo_g", "publish-repo")
pg = load("publish_github_g", "publish-github")


def fake_iso(path):
    """A file that is an ISO 9660 image to anyone who reads it."""
    data = bytearray(0x8800)
    data[0x8000:0x8006] = b"\x01CD001"
    path.write_bytes(bytes(data))


@unittest.skipIf(missing, f"missing {', '.join(missing)}")
class GuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp())
        cls.home, cls.keyring, sub = make_test_key(cls.tmp)
        cls.conf = dict(rp.settings(), GNUPGHOME=str(cls.home), SIGNING_KEY=sub)

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["gpgconf", "--kill", "gpg-agent"],
                       env=dict(os.environ, GNUPGHOME=str(cls.home)))
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.work = pathlib.Path(tempfile.mkdtemp(dir=self.tmp))
        self.debs = self.work / "debs"
        self.debs.mkdir()
        make_deb(self.debs, "raye-demo", "1.0")
        self.out = self.work / "apt"
        # every update channel is published: a mirror never goes out with one missing
        for suite in reversed(pr.channel_suites(self.conf)):
            pr.build(sorted(self.debs.glob("*.deb")), self.out, pr.with_suite(self.conf, suite),
                     keyring=self.keyring)
        self.suite = self.out / "dists" / self.conf["SUITE"]

    def problems(self):
        return rp.audit_tree(self.out, self.conf["SUITE"], self.keyring)

    def assertRefused(self, pattern):
        found = self.problems()
        self.assertTrue(any(pattern in p for p in found), f"{pattern!r} not in {found}")
        with self.assertRaises(rp.PublishError):
            pg.check_tree(self.out, self.conf, self.keyring)

    def secret_key(self, armor):
        args = ["gpg", "--batch", "--export-secret-keys"] + (["--armor"] if armor else [])
        return subprocess.run(args, env=dict(os.environ, GNUPGHOME=str(self.home)),
                              capture_output=True, check=True).stdout

    def test_a_good_tree_may_go_out(self):
        self.assertEqual(self.problems(), [])
        pg.check_tree(self.out, self.conf, self.keyring)

    # a PC on a channel whose suite is not on the mirror fails apt update
    def test_a_tree_without_every_channel_does_not_go_out(self):
        for suite in ("resolute-dev", "resolute-public-beta"):
            with self.subTest(suite=suite):
                shutil.rmtree(self.work / "gone", ignore_errors=True)
                shutil.move(str(self.out / "dists" / suite), str(self.work / "gone"))
                with self.assertRaisesRegex(rp.PublishError, suite):
                    pg.check_tree(self.out, self.conf, self.keyring)
                self.assertTrue(any(suite in p for p in rp.audit_channels(self.out, self.conf, self.keyring)))
                shutil.move(str(self.work / "gone"), str(self.out / "dists" / suite))

    def test_every_channel_suite_is_checked_on_the_mirror(self):
        r2 = load("publish_r2_g", "publish-r2")
        self.assertEqual(r2.public_inreleases(self.conf, "https://dl.example"),
                         [f"https://dl.example/apt/dists/{s}/InRelease"
                          for s in ("resolute", "resolute-public-beta", "resolute-beta", "resolute-dev")])

    # ---- the ISO, never
    def test_an_iso_by_its_name(self):
        (self.out / "pool/main/r/raye-demo/raye-0.1-beta-amd64.iso").write_bytes(b"x")
        self.assertRefused("image file name")

    def test_the_iso_checksum_file(self):
        (self.out / "dists/latest.iso.sha256").write_text("0" * 64 + "  latest.iso\n")
        self.assertRefused("image file name")

    def test_an_iso_under_another_name(self):
        fake_iso(self.out / "pool/main/r/raye-demo/raye-demo_1.0.orig.tar.xz")
        self.assertRefused("ISO 9660 image")

    def test_an_iso_at_the_top_of_the_tree(self):
        fake_iso(self.out / "latest")
        self.assertRefused("not part of an apt tree")

    def test_build_refuses_an_iso_dressed_as_a_source(self):
        src = self.work / "src"
        src.mkdir()
        fake_iso(src / "demo_1.0.tar.xz")
        digest = rp.sha256(src / "demo_1.0.tar.xz")
        (src / "demo_1.0.dsc").write_text(
            f"Format: 3.0 (native)\nSource: demo\nVersion: 1.0\nBinary: demo\n"
            f"Checksums-Sha256:\n {digest} {(src / 'demo_1.0.tar.xz').stat().st_size}"
            " demo_1.0.tar.xz\nFiles:\n 0 0 demo_1.0.tar.xz\n")
        with self.assertRaisesRegex(rp.PublishError, "ISO 9660"):
            pr.build(sorted(self.debs.glob("*.deb")), self.out, self.conf,
                     keyring=self.keyring, dscs=[src / "demo_1.0.dsc"])
        # the published tree is the previous one, untouched
        self.assertEqual(self.problems(), [])

    # ---- secret keys, never
    def test_an_armored_secret_key(self):
        (self.suite / "archive.asc").write_bytes(self.secret_key(armor=True))
        self.assertRefused("secret key material")

    def test_a_binary_secret_key(self):
        (self.suite / "archive.gpg").write_bytes(self.secret_key(armor=False))
        self.assertRefused("secret key material")

    def test_a_gnupg_home(self):
        d = self.out / "pool/main/r/raye-demo/private-keys-v1.d"
        d.mkdir()
        (d / "ABCD.key").write_text("(private-key)")
        self.assertRefused("key or secret file")

    def test_the_r2_credentials(self):
        (self.out / "dists/r2.env").write_text("R2_SECRET_ACCESS_KEY=x\n")
        self.assertRefused("key or secret file")

    # ---- signed by the shipped key, over the Release that is there
    def test_no_inrelease(self):
        (self.suite / "InRelease").unlink()
        self.assertRefused("not signed")

    def test_no_detached_signature(self):
        (self.suite / "Release.gpg").unlink()
        self.assertRefused("not signed")

    def test_release_changed_after_signing(self):
        with open(self.suite / "Release", "a") as f:
            f.write("Extra: 1\n")
        self.assertRefused("does not sign the Release")

    def test_signed_by_another_key(self):
        other = pathlib.Path(tempfile.mkdtemp(dir=self.tmp))
        _, other_ring, _ = make_test_key(other)
        found = rp.audit_tree(self.out, self.conf["SUITE"], other_ring)
        self.assertTrue(any("does not verify" in p for p in found), found)

    def test_unsigned_build_is_not_publishable(self):
        out = self.work / "unsigned"
        pr.build(sorted(self.debs.glob("*.deb")), out, self.conf, signed=False,
                 keyring=self.keyring)
        found = rp.audit_tree(out, self.conf["SUITE"], self.keyring)
        self.assertTrue(any("not signed" in p for p in found), found)

    def test_source_packages_are_published_and_indexed(self):
        src = self.work / "src"
        src.mkdir()
        (src / "demo_1.0.tar.xz").write_bytes(b"\xfd7zXZ\x00 not really")
        digest = rp.sha256(src / "demo_1.0.tar.xz")
        size = (src / "demo_1.0.tar.xz").stat().st_size
        (src / "demo_1.0.dsc").write_text(
            f"Format: 3.0 (native)\nSource: demo\nBinary: demo\nArchitecture: any\n"
            f"Version: 1.0\nMaintainer: Raye <bonjour@rayelinux.com>\n"
            f"Checksums-Sha256:\n {digest} {size} demo_1.0.tar.xz\n"
            f"Files:\n 00000000000000000000000000000000 {size} demo_1.0.tar.xz\n")
        pr.build(sorted(self.debs.glob("*.deb")), self.out, self.conf,
                 keyring=self.keyring, dscs=[src / "demo_1.0.dsc"])
        self.assertTrue((self.out / "pool/main/d/demo/demo_1.0.dsc").is_file())
        sources = (self.suite / "main/source/Sources").read_text()
        self.assertIn("Package: demo", sources)
        self.assertIn("main/source/Sources", (self.suite / "Release").read_text())
        self.assertEqual(self.problems(), [])


if __name__ == "__main__":
    unittest.main()



@unittest.skipIf(missing, f"missing {', '.join(missing)}")
class LargePackageTests(unittest.TestCase):
    """A package GitHub cannot hold (100 MB or more: the Raye kernel, Raye
    Proton) stays on R2 only; the GitHub copy leaves it out and must still
    stay under 1 GB. The limit is moved just under the size of one demo
    package, a random 300 kB one, so no test writes 100 MB."""

    setUpClass = classmethod(GuardTests.setUpClass.__func__)
    tearDownClass = classmethod(GuardTests.tearDownClass.__func__)

    def setUp(self):
        self.work = pathlib.Path(tempfile.mkdtemp(dir=self.tmp))
        debs = self.work / "debs"
        debs.mkdir()
        make_deb(debs, "raye-demo", "1.0")
        big = make_deb(debs, "raye-big", "1.0", payload=os.urandom(300_000).hex())
        self.out = self.work / "apt"
        for suite in reversed(pr.channel_suites(self.conf)):
            pr.build(sorted(debs.glob("*.deb")), self.out, pr.with_suite(self.conf, suite),
                     keyring=self.keyring)
        self.big = next((self.out / "pool").rglob(big.name))
        self.limits = (rp.GITHUB_FILE_LIMIT, rp.TREE_LIMIT)
        rp.GITHUB_FILE_LIMIT = self.big.stat().st_size

    def tearDown(self):
        rp.GITHUB_FILE_LIMIT, rp.TREE_LIMIT = self.limits

    def problems(self):
        return rp.audit_tree(self.out, self.conf["SUITE"], self.keyring)

    def test_a_big_package_may_go_out_on_r2(self):
        self.assertEqual(self.problems(), [])
        pg.check_tree(self.out, self.conf, self.keyring)
        self.assertEqual(rp.r2_only(self.out), [self.big.relative_to(self.out).as_posix()])

    def test_a_big_package_does_not_count_against_the_github_copy(self):
        rp.TREE_LIMIT = rp.github_size(self.out) + 1
        self.assertEqual(self.problems(), [])
        rp.GITHUB_FILE_LIMIT = self.limits[0]               # counted again: over the limit
        self.assertTrue(any("1 GB" in p for p in self.problems()))

    def test_a_big_file_outside_the_pool_is_still_refused(self):
        page = self.out / "dists" / "index.html"
        rp.GITHUB_FILE_LIMIT = page.stat().st_size
        self.assertTrue(any("100 MB" in p and "dists/index.html" in p for p in self.problems()))

    def test_the_github_job_drops_exactly_the_r2_only_files(self):
        big = rp.r2_only(self.out)
        job = pg.apt_job(self.conf, self.out, "today", big)
        self.assertEqual(job.count('rm -f "$work"/'), 1)
        self.assertIn(f'rm -f "$work"/{big[0]}', job)
        self.assertIn("-size +99999999c", job)
        self.assertLess(job.index("rm -f"), job.index("git push"))   # dropped before the push


@unittest.skipIf(missing, f"missing {', '.join(missing)}")
class WinLayerOnR2Tests(unittest.TestCase):
    """Raye WinLayer's big packages (pool/.../raye-wine/) stay on R2 only,
    whatever their size, so the GitHub Pages copy stays under 1 GB; its
    small ones, and every other package, still go to both."""

    setUpClass = classmethod(GuardTests.setUpClass.__func__)
    tearDownClass = classmethod(GuardTests.tearDownClass.__func__)

    def setUp(self):
        self.work = pathlib.Path(tempfile.mkdtemp(dir=self.tmp))
        debs = self.work / "debs"
        debs.mkdir()
        payload = os.urandom(300_000).hex()
        names = {"wine": make_deb(debs, "raye-wine", "1.0", payload=payload),
                 "compat": make_deb(debs, "raye-wine-compat", "1.0"),
                 "other": make_deb(debs, "raye-demo", "1.0", payload=payload)}
        self.out = self.work / "apt"
        for suite in reversed(pr.channel_suites(self.conf)):
            pr.build(sorted(debs.glob("*.deb")), self.out, pr.with_suite(self.conf, suite),
                     keyring=self.keyring)
        self.rel = {k: next((self.out / "pool").rglob(v.name)).relative_to(self.out).as_posix()
                    for k, v in names.items()}
        self.min = rp.R2_ONLY_MIN
        rp.R2_ONLY_MIN = (self.out / self.rel["wine"]).stat().st_size

    def tearDown(self):
        rp.R2_ONLY_MIN = self.min

    def test_a_big_winlayer_package_stays_on_r2(self):
        self.assertEqual(rp.r2_only(self.out), [self.rel["wine"]])

    def test_a_big_winlayer_package_does_not_count_against_the_github_copy(self):
        size = (self.out / self.rel["wine"]).stat().st_size
        with_it = sum(p.stat().st_size for p in self.out.rglob("*") if p.is_file())
        self.assertEqual(rp.github_size(self.out), with_it - size)
        rp.TREE_LIMIT, limit = rp.github_size(self.out) + 1, rp.TREE_LIMIT
        try:
            self.assertEqual(rp.audit_tree(self.out, self.conf["SUITE"], self.keyring), [])
        finally:
            rp.TREE_LIMIT = limit

    def test_small_winlayer_and_other_packages_go_to_github(self):
        r2 = rp.r2_only(self.out)
        self.assertNotIn(self.rel["compat"], r2)
        self.assertNotIn(self.rel["other"], r2)

    def test_the_github_job_drops_the_winlayer_package(self):
        job = pg.apt_job(self.conf, self.out, "today", rp.r2_only(self.out))
        self.assertIn(f'rm -f "$work"/{self.rel["wine"]}', job)
        self.assertEqual(job.count('rm -f "$work"/'), 1)

    def test_a_retired_winlayer_package_needs_no_github_room(self):
        self.assertTrue(rp.stays_on_r2(self.rel["wine"], rp.R2_ONLY_MIN))
        self.assertFalse(rp.stays_on_r2(self.rel["other"], rp.R2_ONLY_MIN))
        self.assertFalse(rp.stays_on_r2("dists/resolute/raye-wine/x", rp.GITHUB_FILE_LIMIT))


class V3KernelStaysOnR2Tests(unittest.TestCase):
    """The x86-64-v3 Raye kernel (release name ...-r1v3-raye), its headers and
    its NVIDIA modules are served from R2 only, so the GitHub Pages copy stays
    under 1 GB. The generic kernel packages and everything else keep the old rule."""

    V3 = "pool/main/l/linux-upstream/"

    def test_the_v3_kernel_packages_stay_on_r2(self):
        for name in ("linux-image-7.3.8-r1v3-raye_7.3.8+raye1_amd64.deb",
                     "linux-headers-7.3.8-r1v3-raye_7.3.8+raye1_amd64.deb",
                     "linux-modules-nvidia-580-open-7.3.8-r1v3-raye_580.196.07-0ubuntu0.26.04.1+raye1_amd64.deb"):
            self.assertTrue(rp.stays_on_r2(self.V3 + name, rp.R2_ONLY_MIN), name)

    def test_the_generic_kernel_packages_do_not_change(self):
        for name in ("linux-headers-7.3.8-r1-raye_7.3.8+raye1_amd64.deb",
                     "linux-modules-nvidia-580-open-7.3.8-r1-raye_580.196.07-0ubuntu0.26.04.1+raye1_amd64.deb"):
            self.assertFalse(rp.stays_on_r2(self.V3 + name, rp.R2_ONLY_MIN), name)

    def test_the_small_v3_metapackage_goes_to_github(self):
        self.assertFalse(rp.stays_on_r2(self.V3 + "raye-kernel-v3_7.3.8+raye1_amd64.deb", 2000))
        self.assertFalse(rp.stays_on_r2(self.V3 + "linux-image-7.3.8-r1v3-raye_x_amd64.deb", 2000))

    def test_only_the_pool_is_concerned(self):
        self.assertFalse(rp.stays_on_r2("dists/x/linux-image-7.3.8-r1v3-raye_x_amd64.deb", rp.R2_ONLY_MIN))
