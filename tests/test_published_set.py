"""An image from the published packages: exactly those, or none at all."""
import hashlib
import importlib.machinery
import importlib.util
import pathlib
import shutil
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
BUILD = HERE / "build.sh"
SUITE = "resolute-dev"
KERNEL = "7.3.8-r1-raye"

loader = importlib.machinery.SourceFileLoader("published_set", str(HERE / "tools/published-set"))
spec = importlib.util.spec_from_loader(loader.name, loader)
published = importlib.util.module_from_spec(spec)
loader.exec_module(published)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = pathlib.Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.keys, ignore_errors=True)
        cls.keys.chmod(0o700)
        cls.gpg("--quick-gen-key", "t@example.org", "ed25519", "sign", "never")
        cls.keyring = cls.keys / "key.gpg"
        cls.gpg("--output", str(cls.keyring), "--export")

    @classmethod
    def gpg(cls, *args):
        subprocess.run(["gpg", "--homedir", str(cls.keys), "--batch", "--pinentry-mode", "loopback",
                        "--passphrase", "", *args], check=True, capture_output=True)

    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.apt, self.out = self.dir / "apt", self.dir / "set"
        self.required = self.dir / "required"
        self.required.write_text("raye-theme\npowerdevil  # the lock\nlinux-raye\nlinux-modules-broadcom-wl-raye\n")
        self.packages = [
            ("raye-theme", "1.0", ""), ("raye-theme", "1.1.0~dev12", ""), ("raye-theme", "1.1.0~dev9", ""),
            ("powerdevil", "4:6.6.7-0ubuntu0.1+raye1", ""),
            ("linux-raye", "7.3.8+raye1", "linux-image-raye (= 7.3.8+raye1)"),
            ("linux-image-raye", "7.3.8+raye1", f"linux-image-{KERNEL} (= 7.3.8+raye1)"),
            (f"linux-image-{KERNEL}", "7.3.8+raye1", ""),
            ("linux-image-7.3.8-r1v3-raye", "7.3.8+raye1", ""),
            ("linux-modules-broadcom-wl-raye", "1", f"linux-modules-broadcom-sta-{KERNEL} (= 6.30+raye1)"),
            (f"linux-modules-broadcom-sta-{KERNEL}", "6.30+raye1", f"linux-image-{KERNEL}"),
            (f"linux-modules-broadcom-sta-{KERNEL}", "6.30+raye2", f"linux-image-{KERNEL}"),
        ]

    def publish(self, suite=SUITE):
        lists = self.apt / "dists" / SUITE
        shutil.rmtree(self.apt, ignore_errors=True)
        (lists / "main/binary-amd64").mkdir(parents=True)
        text = ""
        for name, version, depends in self.packages:
            data = f"{name} {version}".encode()
            path = f"pool/{name}_{version.split(':')[-1]}_amd64.deb"
            (self.apt / path).parent.mkdir(exist_ok=True)
            (self.apt / path).write_bytes(data)
            text += f"Package: {name}\nVersion: {version}\n" + (f"Depends: {depends}\n" if depends else "")
            text += f"Filename: {path}\nSize: {len(data)}\nSHA256: {sha(data)}\nDescription: t\n more\n\n"
        (lists / published.INDEX).write_text(text)
        release = self.dir / "Release"
        release.write_text(f"Suite: {suite}\nSHA256:\n {sha(text.encode())} {len(text)} {published.INDEX}\n")
        self.gpg("--yes", "--output", str(lists / "InRelease"), "--clearsign", str(release))

    def take(self):
        return published.take(self.apt, SUITE, self.out, None, self.keyring, self.required)

    def check(self):
        return published.check(self.out, SUITE, self.keyring, self.required)

    def refused(self, words, call):
        with self.assertRaises(published.Refused) as caught:
            call()
        self.assertIn(words, str(caught.exception))

    def names(self, part):
        return {p.name for p in (self.out / part).iterdir()}

    def test_the_newest_of_each_package_is_taken(self):
        self.publish()
        self.take()
        self.assertEqual(self.names("debs"), {"raye-theme_1.1.0~dev12_amd64.deb",
                                              "powerdevil_6.6.7-0ubuntu0.1+raye1_amd64.deb"})

    def test_the_kernel_comes_with_the_exact_modules_its_names_ask_for(self):
        self.publish()
        self.take()
        self.assertIn(f"linux-modules-broadcom-sta-{KERNEL}_6.30+raye1_amd64.deb", self.names("kernel"))
        self.assertNotIn(f"linux-modules-broadcom-sta-{KERNEL}_6.30+raye2_amd64.deb", self.names("kernel"))
        self.assertFalse([n for n in self.names("kernel") if "r1v3" in n])

    def test_a_missing_package_stops(self):
        self.packages = [p for p in self.packages if p[0] != "powerdevil"]
        self.publish()
        self.refused("powerdevil", self.take)

    def test_missing_broadcom_modules_stop(self):
        self.packages = [p for p in self.packages if "broadcom-sta" not in p[0]]
        self.publish()
        self.refused("broadcom-sta", self.take)

    def test_a_withdrawn_kernel_stops(self):
        self.packages = [tuple(field.replace("7.3.8-r1-raye", "7.0.14-48r6-raye") for field in p) for p in self.packages]
        self.publish()
        self.refused("withdrawn", self.take)

    def test_a_file_that_changed_stops(self):
        self.publish()
        self.take()
        (self.out / "debs/raye-theme_1.1.0~dev12_amd64.deb").write_bytes(b"raye-theme 1.1.0~devXX")
        self.refused("not the published file", self.check)

    def test_a_file_of_an_older_build_stops(self):
        self.publish()
        self.take()
        shutil.copy(self.apt / "pool/raye-theme_1.1.0~dev9_amd64.deb", self.out / "debs")
        self.refused("older or unknown", self.check)

    def test_a_file_that_went_away_stops(self):
        self.publish()
        self.take()
        (self.out / "debs/powerdevil_6.6.7-0ubuntu0.1+raye1_amd64.deb").unlink()
        self.refused("missing", self.check)

    def test_a_changed_list_stops(self):
        self.publish()
        self.take()
        with open(self.out / "Packages", "a") as f:
            f.write("\n")
        self.refused("not the file the signed list names", self.check)

    def test_a_list_nobody_signed_stops(self):
        self.publish()
        lists = self.apt / "dists" / SUITE / "InRelease"
        lists.write_text(lists.read_text().replace(f"Suite: {SUITE}", "Suite: resolute-xyz"))
        self.refused("not signed", self.take)

    def test_the_list_of_another_channel_stops(self):
        self.publish(suite="resolute")
        self.refused("not the one of", self.take)


class Build(unittest.TestCase):
    """The functions of build.sh, run on their own."""

    def run_function(self, name, setup, *args):
        text = BUILD.read_text()
        body = text[text.index(f"\n{name}() {{"):]
        body = body[:body.index("\n}\n") + 3]
        script = f"set -euo pipefail\ndie() {{ echo \"$*\" >&2; exit 1; }}\n{setup}\n{body}\n{name} \"$@\"\n"
        r = subprocess.run(["bash", "-c", script, "test", *args], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def suite(self, version, suite):
        return self.run_function("check_image_suite", f"version='{version}' IMAGE_SUITE={suite}")

    def test_only_a_dev_version_may_follow_the_dev_channel(self):
        self.assertEqual(self.suite("4.0 Dev", "resolute-dev")[0], 0)
        self.assertEqual(self.suite("4.0", "resolute")[0], 0)
        code, said = self.suite("4.0", "resolute-dev")
        self.assertEqual(code, 1)
        self.assertIn("is a release", said)
        self.assertEqual(self.suite("4.0 Dev", "resolute-beta")[0], 1)

    def test_kernel_folder_must_be_whole(self):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            names = [f"linux-image-{KERNEL}", f"linux-headers-{KERNEL}", "linux-raye", "linux-image-raye",
                     "linux-headers-raye", f"linux-modules-nvidia-580-{KERNEL}",
                     f"linux-modules-broadcom-sta-{KERNEL}", "linux-modules-broadcom-wl-raye"]
            for n in names:
                (t / f"{n}_1_amd64.deb").touch()
            self.assertEqual(self.run_function("check_kernel_debs", "", str(t)), (0, ""))
            for n in names:
                (t / f"{n}_1_amd64.deb").unlink()
                self.assertEqual(self.run_function("check_kernel_debs", "", str(t))[0], 1, n)
                (t / f"{n}_1_amd64.deb").touch()
            (t / "linux-image-7.0.14-48r6-raye_1_amd64.deb").touch()
            self.assertIn("withdrawn", self.run_function("check_kernel_debs", "", str(t))[1])

    def test_ubuntus_newer_build_in_the_image_is_named(self):
        with tempfile.TemporaryDirectory() as t:
            debs = pathlib.Path(t) / "debs"
            debs.mkdir()
            (debs / "Packages").write_text("Package: powerdevil\nVersion: 4:6.6.7-0ubuntu0.1+raye1\n\n"
                                           "Package: raye-proton\nVersion: 1\n\n")
            root = 'in_root() { case "$*" in *powerdevil) echo "ii  %s" ;; *) return 1 ;; esac; }'
            ours = self.run_function("check_raye_versions", f"WORK={t}\n" + root % "4:6.6.7-0ubuntu0.1+raye1")
            self.assertEqual(ours, (0, ""))
            code, said = self.run_function("check_raye_versions", f"WORK={t}\n" + root % "4:6.6.7-0ubuntu0.2")
            self.assertEqual(code, 1)
            self.assertIn("powerdevil in the image is 4:6.6.7-0ubuntu0.2", said)


if __name__ == "__main__":
    unittest.main()
