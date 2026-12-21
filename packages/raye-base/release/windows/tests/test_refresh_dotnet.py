"""refresh-dotnet-verbs: the pinned .NET Desktop Runtimes follow Microsoft's
published releases, only when the download matches the published SHA-512."""
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
TOOL = HERE.parents[2] / "refresh-dotnet-verbs"


class Refresh(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="dotnet-verbs-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.verbs = self.tmp / "verbs"
        self.verbs.mkdir()
        for name in ("dotnetdesktop10.verb", "dotnetdesktop11.verb"):
            shutil.copy(HERE.parent / "verbs" / name, self.verbs / name)

    def publish(self, channel, version, content, sha512=None):
        exe = self.tmp / ("windowsdesktop-runtime-%s-win-x64.exe" % version)
        exe.write_bytes(content)
        meta = self.tmp / channel / "releases.json"
        meta.parent.mkdir(exist_ok=True)
        meta.write_text(json.dumps({"latest-release": version, "releases": [{
            "release-version": version, "windowsdesktop": {"version": version, "files": [{
                "name": "windowsdesktop-runtime-win-x64.exe", "rid": "win-x64", "url": exe.as_uri(),
                "hash": sha512 or hashlib.sha512(content).hexdigest()}]}}]}))

    def refresh(self):
        return subprocess.run([sys.executable, "-I", str(TOOL), "--verbs", str(self.verbs),
                               "--metadata", self.tmp.as_uri()], capture_output=True, text=True)

    def test_a_new_release_is_pinned_everywhere_in_its_verb(self):
        self.publish("10.0", "10.0.99", b"ten")
        self.publish("11.0", "11.0.99", b"eleven")

        done = self.refresh()

        self.assertEqual(done.returncode, 0, done.stderr)
        verb = (self.verbs / "dotnetdesktop10.verb").read_text()
        self.assertNotRegex(verb, r"10\.0\.(?!99)\d")
        self.assertIn(hashlib.sha256(b"ten").hexdigest(), verb)
        self.assertIn("windowsdesktop-runtime-10.0.99-win-x64.exe", verb)
        self.assertIn("release-metadata/10.0/releases.json", verb)

    def test_a_download_that_does_not_match_changes_nothing(self):
        before = (self.verbs / "dotnetdesktop10.verb").read_text()
        self.publish("10.0", "10.0.99", b"ten", sha512="0" * 128)
        self.publish("11.0", "11.0.99", b"eleven")

        done = self.refresh()

        self.assertNotEqual(done.returncode, 0)
        self.assertEqual((self.verbs / "dotnetdesktop10.verb").read_text(), before)


if __name__ == "__main__":
    unittest.main()
