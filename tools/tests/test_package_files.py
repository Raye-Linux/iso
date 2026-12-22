# SPDX-License-Identifier: GPL-3.0-or-later
"""check-sources and publish-package-files."""
import hashlib
import importlib.machinery
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
TOOLS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import raye_publish as rp  # noqa: E402
import raye_sources as rs  # noqa: E402


def tool(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(TOOLS / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


ppf, cs, pr = tool("publish-package-files"), tool("check-sources"), tool("publish-repo")
TABLE = {"repositories": {"raye-store": "store", "linux-*": "kernel"}, "not_copied": {"linux-old": "no recipe"}}


class PackageFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tree = pathlib.Path(tmp.name)
        self.add("resolute", "raye-store", "2.0~rc1", b"store one")
        self.add("resolute-dev", "raye-store", "2.1", b"store two!")
        self.add("resolute", "linux-old", "6.12", b"old kernel")

    def add(self, suite, name, version, blob):
        path = f"pool/main/{name[0]}/{name}/{name}_{version}_all.deb"
        (self.tree / path).parent.mkdir(parents=True, exist_ok=True)
        (self.tree / path).write_bytes(blob)
        index = self.tree / f"dists/{suite}/main/binary-amd64/Packages"
        index.parent.mkdir(parents=True, exist_ok=True)
        with open(index, "a") as out:
            out.write(f"Package: {name}\nVersion: {version}\nFilename: {path}\nSize: {len(blob)}\n"
                      f"SHA256: {hashlib.sha256(blob).hexdigest()}\n\n")

    def listed(self, old=()):
        return ppf.merge(dict(old), rs.files(self.tree), TABLE)

    def test_the_list_has_every_file_of_every_suite_but_those_without_public_recipe(self):
        self.assertEqual(sorted(self.listed()), ["pool/main/r/raye-store/raye-store_2.0~rc1_all.deb",
                                                 "pool/main/r/raye-store/raye-store_2.1_all.deb"])

    def test_source_files_are_listed_too(self):
        index = self.tree / "dists/resolute/main/source/Sources"
        index.parent.mkdir(parents=True)
        index.write_text("Package: raye-store\nDirectory: pool/main/r/raye-store\nChecksums-Sha256:\n"
                         f" {'a' * 64} 12 raye-store_2.1.dsc\nFiles:\n {'b' * 32} 12 raye-store_2.1.dsc\n")
        self.assertEqual(self.listed()["pool/main/r/raye-store/raye-store_2.1.dsc"], "a" * 64)

    def test_a_file_that_left_the_channels_stays_in_the_list(self):
        self.assertIn("pool/main/r/raye-store/gone.deb", self.listed({"pool/main/r/raye-store/gone.deb": "c" * 64}))

    def test_a_version_with_other_contents_than_before_is_refused(self):
        with self.assertRaises(rp.PublishError):
            self.listed({"pool/main/r/raye-store/raye-store_2.1_all.deb": "c" * 64})

    def test_two_files_that_would_share_a_name_are_refused(self):
        self.add("resolute", "raye-store", "2.0.rc1", b"other")
        with self.assertRaises(rp.PublishError):
            self.listed()

    def test_the_sums_name_the_files_as_github_does(self):
        out = ppf.texts(self.listed())
        digest = hashlib.sha256(b"store one").hexdigest()
        self.assertIn(f"{digest}  raye-store_2.0.rc1_all.deb\n", out["SHA256SUMS"])
        self.assertIn(f"{digest}  pool/main/r/raye-store/raye-store_2.0~rc1_all.deb\n", out["FILES"])


class Sources(unittest.TestCase):
    def ask(self, *fields, tags=(), before=(), public=lambda *a: False):
        return cs.problems(fields, "Raye-Linux", TABLE, set(before), lambda org, repo: set(tags), public)

    def test_a_version_with_its_tag_passes(self):
        self.assertEqual(self.ask({"Package": "raye-store", "Version": "2.0~rc1"}, tags={"raye-store/2.0_rc1"}), ([], 0))

    def test_a_version_without_tag_is_refused(self):
        self.assertIn("no tag raye-store/2.1", self.ask({"Package": "raye-store", "Version": "2.1"})[0][0])

    def test_the_source_name_counts_not_the_package_name(self):
        f = {"Package": "store-data", "Source": "raye-store (2.1)", "Version": "9"}
        self.assertEqual(self.ask(f, tags={"raye-store/2.1"}), ([], 0))

    def test_an_unknown_package_is_refused(self):
        self.assertIn("no repository", self.ask({"Package": "new-thing", "Version": "1"})[0][0])

    def test_a_public_commit_is_enough_and_a_private_one_is_not(self):
        f = {"Package": "linux-raye", "Version": "7.3", "Raye-Commit": "a" * 40}
        self.assertEqual(self.ask(f, public=lambda *a: True), ([], 0))
        self.assertIn("is not public", self.ask(f)[0][0])

    def test_a_build_with_unsaved_changes_is_refused(self):
        f = {"Package": "linux-raye", "Version": "7.3", "Raye-Commit": "a" * 40 + "-dirty"}
        self.assertIn("unsaved changes", self.ask(f, public=lambda *a: True)[0][0])

    def test_versions_older_than_the_check_pass_and_are_counted(self):
        self.assertEqual(self.ask({"Package": "raye-store", "Version": "1.0"}, before={("raye-store", "1.0")}), ([], 1))

    def test_publish_repo_stops_before_it_signs(self):
        asked = []

        def runner(code):
            def run(cmd):
                asked.append(cmd[1:])
                return subprocess.CompletedProcess(cmd, code)
            return run
        pr.public_sources(["one", "two"], runner(0))
        self.assertEqual(asked, [["--debs", "one", "--debs", "two"]])
        with self.assertRaisesRegex(rp.PublishError, "no public source"):
            pr.public_sources(["one"], runner(1))

    def test_every_package_of_the_real_table_has_one_repository(self):
        table = rs.load()
        self.assertEqual(rs.repository_of("linux-modules-nvidia-580-raye", table), "kernel")
        self.assertEqual(rs.repository_of("raye-proton", table), "raye-proton")
        self.assertIsNone(rs.repository_of("something-else", table))


if __name__ == "__main__":
    unittest.main()
