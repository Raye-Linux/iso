# SPDX-License-Identifier: GPL-3.0-or-later
"""The watch that starts raye-notices. --once: exit 0 when raye-notices must
look, 1 when it surely has nothing to say."""
import json
import os
import pathlib
import subprocess
import tempfile
import time
import unittest

from test_notices import NOTICES, rn

HELPER = os.environ.get("RAYE_HELPER", str(NOTICES.parents[1] / "helpers/target/release/raye-helper"))
SOURCE = (NOTICES.parents[1] / "helpers/src/notices_watch.rs").read_text()
LOOK, NOTHING = 0, 1


class Due(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.state = self.root / "raye-notices.json"
        self.busctl("u 4")
        self.env = {"PATH": f"{self.root}/bin:/usr/bin:/bin", "HOME": str(self.root), "XDG_SESSION_ID": "7",
                    "XDG_RUNTIME_DIR": str(self.root), "RAYE_NOTICES_ROOT": str(self.root)}
        self.session = rn.session_key(self.env)
        self.write(tick=5)

    def busctl(self, answer):
        file = self.root / "bin/busctl"
        file.parent.mkdir(exist_ok=True)
        file.write_text("#!/bin/sh\n" + (f"echo '{answer}'\n" if answer else "exit 1\n"))
        file.chmod(0o755)

    def write(self, tick, shown=(), session=None):
        rn.write_state(self.state, {"session": session or self.session, "tick": tick, "shown": list(shown)})

    def battery(self, **values):
        folder = self.root / "sys/class/power_supply/BAT0"
        folder.mkdir(parents=True, exist_ok=True)
        for name, value in dict(type="Battery", **values).items():
            (folder / name).write_text(f"{value}\n")

    def ask(self):
        done = subprocess.run([HELPER, "raye-notices-watch", "--once"], env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(done.stdout + done.stderr, "")
        return done.returncode

    def test_a_quiet_minute_is_only_counted_in_the_same_file(self):
        self.assertEqual(self.ask(), NOTHING)
        self.assertEqual(json.loads(self.state.read_text()), {"session": self.session, "tick": 6, "shown": []})
        self.assertEqual(self.ask(), NOTHING)
        self.assertEqual(rn.read_state(self.state)["tick"], 7)

    def test_a_new_session_starts_raye_notices(self):
        self.state.unlink()
        self.assertEqual(self.ask(), LOOK)
        self.write(tick=5, session="another/7")
        self.assertEqual(self.ask(), LOOK)

    def test_the_drives_are_still_looked_at_every_half_hour(self):
        looks = []
        self.write(tick=1)
        for minute in range(1, 61):
            if self.ask() == LOOK:
                looks.append(minute)
                self.write(tick=minute + 1)  # what raye-notices does
        self.assertEqual(looks, [30, 60])

    def test_a_notice_that_is_up_stays_followed(self):
        self.write(tick=5, shown=[["disk", "disk:1", 1]])
        self.assertEqual(self.ask(), LOOK)

    def test_a_network_that_wants_a_sign_in(self):
        self.busctl("u 2")
        self.assertEqual(self.ask(), LOOK)
        self.busctl(None)
        self.assertEqual(self.ask(), NOTHING)

    def test_a_battery_near_its_limit(self):
        self.battery(status="Discharging", capacity=90)
        self.assertEqual(self.ask(), NOTHING)
        self.battery(status="Discharging", capacity=25)
        self.assertEqual(self.ask(), LOOK)
        self.battery(status="Charging", capacity=5)
        self.assertEqual(self.ask(), NOTHING)
        self.battery(status="Discharging", capacity="")
        self.assertEqual(self.ask(), LOOK)
        # a mouse
        self.battery(status="Discharging", capacity=5, scope="Device")
        self.assertEqual(self.ask(), NOTHING)

    def test_a_full_disk(self):
        # a file system without free space, in a namespace of its own
        full = self.root / "full"
        full.mkdir()
        script = ('mount -t tmpfs -o size=1M none "$0" && export HOME="$0" && exec "$1" raye-notices-watch --once')
        done = subprocess.run(["unshare", "-rm", "sh", "-c", script, str(full), HELPER], env=self.env,
                              capture_output=True, text=True)
        if "unshare" in done.stderr or "mount" in done.stderr:
            self.skipTest("no namespace here: " + done.stderr.strip())
        self.assertEqual(done.returncode, LOOK, done.stderr)

    def test_a_damaged_or_locked_state_starts_raye_notices(self):
        for text in ("", "{not json", "[]", "\x00"):
            self.state.write_text(text)
            self.assertEqual(self.ask(), LOOK, text)

    def test_the_limits_are_those_of_raye_notices(self):
        self.assertIn("LOW_DISK_BYTES: u64 = %d << 30;" % (rn.LOW_DISK_BYTES // rn.GIB), SOURCE)
        self.assertIn("LOW_DISK_PERCENT: u64 = %d;" % round(rn.LOW_DISK_SHARE * 100), SOURCE)
        self.assertIn("HEALTH_EVERY_TICKS: u64 = %d;" % rn.HEALTH_EVERY_TICKS, SOURCE)
        self.assertIn('PORTAL: &str = "u %d";' % rn.PORTAL, SOURCE)

    def test_the_file_of_the_network_hook_comes_before_the_question(self):
        file = self.root / "run/raye/connectivity"
        hook = lambda event, **state: subprocess.run(
            ["sh", str(NOTICES / "50-raye-connectivity"), "none", event], check=True,
            env={"PATH": "/usr/bin:/bin", "RAYE_CONNECTIVITY": str(file), **state})
        hook("up")
        self.assertFalse(file.exists())
        hook("connectivity-change", CONNECTIVITY_STATE="PORTAL")
        self.assertEqual(self.ask(), LOOK)
        self.busctl("u 2")
        for state in ("FULL", "LIMITED", "NONE"):
            hook("connectivity-change", CONNECTIVITY_STATE=state)
            self.assertEqual(self.ask(), NOTHING, state)
        hook("connectivity-change")
        self.assertEqual(file.read_text(), "UNKNOWN\n")
        self.assertEqual(self.ask(), NOTHING)

    def test_the_watch_starts_raye_notices_only_when_it_is_due(self):
        calls = self.root / "calls"
        systemctl = self.root / "bin/systemctl"
        # the first start fails: the watch goes on
        systemctl.write_text(f'#!/bin/sh\necho "$@" >> {calls}\n[ "$(wc -l < {calls})" -gt 1 ]\n')
        systemctl.chmod(0o755)
        watch = subprocess.Popen([HELPER, "raye-notices-watch"], env=dict(self.env, RAYE_NOTICES_EVERY="20"),
                                 stderr=subprocess.PIPE, text=True)
        self.addCleanup(watch.stderr.close)
        self.addCleanup(watch.wait)
        self.addCleanup(watch.kill)
        self.write(tick=31)
        time.sleep(0.3)
        self.assertFalse(calls.exists())
        self.assertGreater(rn.read_state(self.state)["tick"], 31)
        self.battery(status="Discharging", capacity=5)
        end = time.monotonic() + 10
        while time.monotonic() < end and (not calls.exists() or calls.read_text().count("\n") < 2):
            time.sleep(0.02)
        self.assertIsNone(watch.poll())
        self.assertEqual(set(calls.read_text().splitlines()), {"--user --no-block start raye-notices.service"})
        self.assertGreater(calls.read_text().count("\n"), 1)
