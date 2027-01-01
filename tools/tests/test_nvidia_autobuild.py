# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import gzip
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import lzma
from pathlib import Path
from types import SimpleNamespace
import subprocess
import tempfile
import unittest
from unittest.mock import patch

loader = SourceFileLoader("nvidia_autobuild", str(Path(__file__).resolve().parents[1] / "nvidia-autobuild"))
spec = spec_from_loader(loader.name, loader)
nv = module_from_spec(spec)
loader.exec_module(nv)

R4 = "7.0.14-44r4-raye"
R5 = "7.0.14-44r5-raye"
VERSION = "595.99.02-0ubuntu1"


class NvidiaAutobuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.tree = self.root / "apt"
        self.config = self.root / "branches"
        self.config.write_text("580\n580-open\n595-open\n620-open\n")
        self.args = argparse.Namespace(branches_file=self.config, tree=self.tree,
                                       chroot=self.root / "chroot", dry_run=False,
                                       no_publish=False, min_free_gb=8)
        self.calls = []
        self.versions = {"580": "580.178.04", "580-open": "580.178.04", "595-open": VERSION,
                         "620-open": "(none)", "630-open": "635.10", "640-open": "640.11",
                         "650-server": "650.12", "660": "660.12"}
        for suite, release, version, suffix in zip(
                nv.SUITES, (R4, R4, R5, R4), ("7.0.14-44r4",) * 2 + ("7.0.14-44r5", "7.0.14-44r4"),
                ("", ".xz", ".gz", "")):
            self.index(suite, f"Package: linux-image-raye\nVersion: {version}\n"
                              f"Depends: linux-image-{release} (= {version})\n"
                              "Architecture: amd64\nFilename: pool/image-meta.deb\n", suffix=suffix)

    def apt(self, args, *command, capture=False):
        self.calls.append(command)
        if command[:2] == ("apt-get", "update"):
            return
        if command[-2] == "pkgnames":
            prefix = command[-1]
            return "\n".join(prefix + branch for branch in self.versions)
        if command[-2] == "policy":
            version = self.versions.get(command[-1].removeprefix("nvidia-kernel-source-"), "(none)")
            return f"  Installed: (none)\n  Candidate: {version}\n"
        self.fail(f"Unexpected chroot command {command}")

    def index(self, suite, content, *, suffix="", index="binary-amd64/Packages"):
        path = nv.indexes(self.tree, suite) / (index + suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        compressor = {".xz": lzma.compress, ".gz": gzip.compress}.get(suffix)
        path.write_bytes(compressor(content.encode()) if compressor else content.encode())

    def deb(self, name, version, arch="amd64"):
        path = self.tree / "pool" / f"{name}_{version}_{arch}.deb"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("test")
        return nv.Deb(name, version, arch, path)

    def test_branch_selection_updates_configuration(self):
        with patch.object(nv, "chroot", self.apt):
            selected, added = nv.select_branches(self.args)
        self.assertEqual(added, ["640-open"])
        self.assertEqual(set(selected), {"580", "580-open", "595-open", "640-open"})
        self.assertEqual(self.config.read_text(), "580\n580-open\n595-open\n620-open\n640-open\n")
        self.assertEqual(self.calls[0], ("apt-get", "update", "-q"))

    def test_kernels_and_already_built_detection(self):
        kernels = dict(target for suite in nv.SUITES
                       for target in nv.kernel_targets(nv.packages(self.tree, suite)))
        self.assertEqual(kernels, {R4: "7.0.14-44r4", R5: "7.0.14-44r5"})
        name = nv.module_name("595-open", R4)
        self.deb(name, VERSION + "+raye10")
        self.deb(nv.module_name("595-open", R5), "595.1-0ubuntu1+raye1")
        with patch.object(nv, "run", side_effect=lambda *args, **kwargs: args[2].stem.split("_")[1]):
            pool = nv.pool_debs(self.tree)
        self.assertEqual(list(nv.builds(pool, kernels, {"595-open": VERSION})),
                         [(R5, "595-open", VERSION)])

    def test_composition_and_publish_keep_binaries_and_sources(self):
        suite = "resolute-dev"
        package = nv.module_name("595-open", R5)
        old = [self.deb("base", "1"), self.deb("base", "2"), self.deb(package, "2"),
               self.deb(package, "1"), self.deb("linux-modules-nvidia-580-raye", "1")]
        self.index(suite, "\n".join(
            f"Package: {deb.name}\nVersion: {deb.version}\nArchitecture: {deb.arch}\n"
            f"Filename: {deb.path.relative_to(self.tree)}\n" for deb in old))
        new = self.deb(package, "3")
        files, adds = nv.composition(self.tree, suite, [new])
        self.assertEqual(adds, [new])
        self.assertEqual(set(files), {old[0], old[1], old[4], new})

        for channel in (suite, "resolute"):
            names = [f"{channel}.dsc", f"{channel}.tar.xz"]
            self.index(channel, "Directory: pool\nChecksums-Sha256:\n" +
                       "".join(f" abc 4 {name}\n" for name in names),
                       index="source/Sources", suffix=".gz")
            for name in names:
                (self.tree / "pool" / name).write_text("test")

        def publisher(*command, **kwargs):
            if "--check" in command:
                stage = command[2]
                self.assertTrue((stage / "pool/resolute.dsc").exists())
                return
            binaries = command[command.index("--debs") + 1]
            sources = command[command.index("--sources") + 1]
            stage = command[command.index("--out") + 1]
            self.assertEqual(set(p.name for p in binaries.iterdir()), {deb.path.name for deb in files})
            self.assertEqual(set(p.name for p in sources.iterdir()),
                             {"resolute-dev.dsc", "resolute-dev.tar.xz"})
            (stage / "pool/resolute.dsc").unlink()
            (stage / "pool/resolute.tar.xz").unlink()

        before = (nv.indexes(self.tree, "resolute") / "source/Sources.gz").read_bytes()
        with patch.object(nv, "run", side_effect=publisher) as run:
            nv.publish(self.tree, suite, files)
        self.assertEqual(run.call_count, 2)
        self.assertEqual((self.tree / "pool/resolute.tar.xz").read_text(), "test")
        self.assertEqual((nv.indexes(self.tree, "resolute") / "source/Sources.gz").read_bytes(), before)

    def test_keeps_old_module_required_by_an_unchanged_meta(self):
        suite = "resolute-beta"
        name = nv.module_name("595-open", R4)
        meta = nv.module_name("595-open", "raye")
        self.index(suite, f"Package: {name}\nVersion: 1\nArchitecture: amd64\n"
                          "Filename: pool/old.deb\n\n"
                          f"Package: {meta}\nVersion: 1\nArchitecture: amd64\n"
                          f"Depends: {name} (= 1)\nFilename: pool/meta.deb\n")
        new = self.deb(name, "2")
        files, added = nv.composition(self.tree, suite, [new])
        self.assertEqual(added, [new])
        self.assertEqual([deb.path.name for deb in files], ["old.deb", "meta.deb", new.path.name])

    def test_a_raised_module_goes_with_its_raised_meta(self):
        name, meta = nv.module_name("620-open", R5), nv.module_name("620-open", "raye")
        old, new = (self.deb(meta, v) for v in ("7.3.8+raye1+nv620.85.02", "7.3.8+raye1+nv620.85.02+raye2"))
        other = self.deb(meta, "7.3.8+raye1+nv620.85.020")
        pool = {deb[:3]: deb for deb in (other, old, new)}
        depends = {old.path: f"{name} (= 620.85.02+raye1), x", new.path: f"{name} (= 620.85.02+raye2), x",
                   other.path: f"{name} (= 620.85.02+raye3)"}
        with patch.object(nv, "run", side_effect=lambda *command, capture: depends[command[2]]):
            for revision, found in (("raye1", old), ("raye2", new), ("raye3", None)):
                module = nv.Deb(name, f"620.85.02+{revision}", "amd64", Path("m.deb"))
                self.assertEqual(nv.meta_for(pool, old, module), found)

    def test_disk_guard_stops_before_any_build(self):
        errors = []
        counts = {}
        self.args.no_publish = True
        with patch.object(nv, "chroot", self.apt), patch.object(
                nv.shutil, "disk_usage", return_value=SimpleNamespace(free=1)
        ) as disk, patch.object(nv, "build_module") as build:
            nv.execute(self.args, self.root, errors, counts)
        disk.assert_called_once_with("/")
        build.assert_not_called()
        self.assertIn("stopping builds", errors[0])
        self.assertEqual(counts["built"], 0)

    def test_dry_run_writes_nothing(self):
        def snapshot():
            return {path.relative_to(self.root): path.read_bytes() if path.is_file() else None
                    for path in self.root.rglob("*")}

        before = snapshot()
        with patch.object(nv, "chroot", self.apt), patch.object(nv, "LOCK", self.root / "lock"), \
                patch.object(nv, "LOG", self.root / "log"), patch.object(nv, "run") as command:
            result = nv.main(["--branches-file", str(self.config), "--tree", str(self.tree),
                              "--chroot", str(self.args.chroot), "--dry-run"])
        self.assertEqual(result, 0)
        self.assertEqual(snapshot(), before)
        self.assertTrue(all(cmd[0] == "apt-cache" for cmd in self.calls))
        command.assert_not_called()

    def test_publishes_dev_then_beta_using_live_indexes_under_lock(self):
        output = self.root / "output"
        output.mkdir()
        self.args.kernel_dir = Path("/build/noyau/kernel")
        version = "7.0.14-44r5"
        for release, kver in ((R4, "7.0.14-44r4"), (R5, version)):
            self.deb(f"linux-headers-{release}", kver)
        locked = False
        published = []

        def lock_held(*args):
            nonlocal locked
            locked = True
            self.index("resolute-dev", f"Package: linux-image-raye\nVersion: {version}\n"
                       f"Depends: linux-image-{R5} (= {version})\nArchitecture: amd64\n"
                       "Filename: pool/image-meta.deb\n\nPackage: added-while-building\n"
                       "Version: 1\nArchitecture: amd64\nFilename: pool/other.deb\n")

        def build(args, work, headers, release, branch, candidate, out):
            name = nv.module_name(branch, release)
            path = out / f"{name}_{candidate}+raye1_amd64.deb"
            path.touch()
            return nv.Deb(name, candidate + "+raye1", "amd64", path)

        def metas(args, work, release, kver, pool, modules):
            [module] = modules
            self.assertEqual(module.name, nv.module_name("595-open", release))
            name = nv.module_name("595-open", "raye")
            ver = f"{kver}+nv595.99.02"
            path = work / f"{name}_{ver}_amd64.deb"
            path.touch()
            return [nv.Deb(name, ver, "amd64", path)]

        def publish(tree, suite, files):
            self.assertTrue(locked)
            published.append((suite, [deb.name for deb in files],
                              [deb.version for deb in files if deb.name.endswith("595-open-raye")]))

        errors, counts = [], {"published": 0}
        with patch.object(nv, "select_branches", return_value=({"595-open": VERSION}, [])), \
                patch.object(nv, "LOCK", self.root / "lock"), patch.object(nv.fcntl, "flock", side_effect=lock_held), \
                patch.object(nv, "build_module", side_effect=build), patch.object(nv, "meta_debs", side_effect=metas), \
                patch.object(nv, "space_available", return_value=True), patch.object(nv, "publish", side_effect=publish):
            nv.execute(self.args, output, errors, counts)
        self.assertEqual(errors, [])
        self.assertEqual([suite for suite, _, _ in published], list(nv.TARGETS))
        self.assertIn("added-while-building", published[0][1])
        self.assertEqual(published[0][2], ["7.0.14-44r5+nv595.99.02"])
        self.assertEqual(published[1][2], ["7.0.14-44r4+nv595.99.02"])

    def test_one_failed_build_does_not_stop_the_next(self):
        errors, counts = [], {}
        self.args.no_publish = True
        for release, version in ((R4, "7.0.14-44r4"), (R5, "7.0.14-44r5")):
            self.deb(f"linux-headers-{release}", version)

        def build(args, work, headers, release, branch, version, output):
            self.assertTrue(work.is_dir())
            if release == R4:
                raise subprocess.CalledProcessError(1, "build-nvidia-modules.sh")
            return nv.Deb(nv.module_name(branch, release), version + "+raye1", "amd64", headers)

        with patch.object(nv, "select_branches", return_value=({"595-open": VERSION}, [])), \
                patch.object(nv, "build_module", side_effect=build), \
                patch.object(nv, "meta_debs", return_value=()), patch.object(nv, "space_available", return_value=True):
            nv.execute(self.args, self.root, errors, counts)
        self.assertEqual(counts["built"], 1)
        self.assertEqual(len(errors), 1)
        self.assertIn(R4, errors[0])
        self.assertEqual(list((self.args.chroot / "build/nvauto").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
