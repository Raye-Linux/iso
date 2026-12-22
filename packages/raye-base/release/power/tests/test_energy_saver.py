# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-energy-saver on a fake machine and a fake power daemon: on when the
charger comes out, back when it goes in, at a battery level, never against
the person, and the screen a little dimmer only while it is on.

    python3 -B -m unittest discover -s release/power/tests
"""
import os
import pathlib
import subprocess
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
HELPER = os.environ.get("RAYE_HELPER", str(HERE.parents[2] / "helpers/target/release/raye-helper"))
UNIT = HERE.parent / "raye-energy-saver.service"

# the power daemon and the session's backlight call, as busctl reaches them
BUSCTL = """#!/bin/sh
echo "$*" >> "$PC/calls"
[ -e "$PC/no-daemon" ] && exit 1
case "$*" in
    *get-property*ActiveProfile) printf 's "%s"\\n' "$(cat "$PC/profile")" ;;
    *set-property*ActiveProfile*) for v; do :; done; echo "$v" > "$PC/profile" ;;
    *SetBrightness*) for v; do :; done; echo "$v" > "$PC/sys/class/backlight/intel_backlight/brightness" ;;
    *) exit 1 ;;
esac
"""


KEEP = []


def setUpModule():
    # a checkout has none; the package build always has (debian/rules)
    if not os.path.exists(HELPER):
        raise unittest.SkipTest("raye-helper is not compiled")


def tearDownModule():
    for pc in KEEP:
        pc.close()


class Laptop:
    def __init__(self, on_battery=True, level=80, profile="balanced", turn_on_at=None, dims=None, brightness=(400, 400)):
        self.tmp = tempfile.TemporaryDirectory()
        KEEP.append(self)
        self.root = pathlib.Path(self.tmp.name)
        self.home = self.root / "config"
        self.home.mkdir()
        self.put("profile", profile)
        self.put("busctl", BUSCTL)
        (self.root / "busctl").chmod(0o755)
        self.put("sys/class/power_supply/BAT0/type", "Battery")
        self.put("sys/class/power_supply/AC/type", "Mains")
        self.put("sys/class/backlight/intel_backlight/brightness", str(brightness[0]))
        self.put("sys/class/backlight/intel_backlight/max_brightness", str(brightness[1]))
        self.power(on_battery, level)
        self.configure(turn_on_at, dims)
        self.env = {"PATH": "/usr/bin:/bin", "PC": str(self.root), "RAYE_POWER_ROOT": str(self.root),
                    "RAYE_POWER_BUSCTL": str(self.root / "busctl"), "XDG_CONFIG_HOME": str(self.home)}
        self.saver = self.start("--steps", stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def start(self, *args, **pipes):
        return subprocess.Popen([HELPER, "raye-energy-saver", *args], env=self.env, text=True, **pipes)

    def close(self):
        self.saver.communicate()
        self.tmp.cleanup()

    @property
    def profile(self):
        return (self.root / "profile").read_text().strip()

    @profile.setter
    def profile(self, name):
        self.put("profile", name)

    def put(self, name, text):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text + "\n")

    def power(self, on_battery, level=None):
        self.put("sys/class/power_supply/AC/online", "0" if on_battery else "1")
        self.put("sys/class/power_supply/BAT0/status", "Discharging" if on_battery else "Charging")
        if level is not None:
            self.put("sys/class/power_supply/BAT0/capacity", str(level))

    def configure(self, turn_on_at=None, dims=None):
        lines = ["[EnergySaver]"]
        if turn_on_at is not None:
            lines.append(f"TurnOnAt={turn_on_at}")
        if dims is not None:
            lines.append(f"LowerBrightness={'true' if dims else 'false'}")
        (self.home / "raye-settingsrc").write_text("\n".join(lines) + "\n")

    def brightness(self):
        return int((self.root / "sys/class/backlight/intel_backlight/brightness").read_text())

    def step(self):
        self.saver.stdin.write("\n")
        self.saver.stdin.flush()
        return self.saver.stdout.readline().strip()


class EnergySaver(unittest.TestCase):
    def test_unplugging_turns_it_on_and_plugging_in_gives_the_mode_back(self):
        pc = Laptop(on_battery=False, profile="balanced")
        self.assertEqual(pc.step(), "charger")
        self.assertEqual(pc.profile, "balanced")
        pc.power(True, 80)
        self.assertEqual(pc.step(), "saver on")
        self.assertEqual(pc.profile, "power-saver")
        pc.step()
        self.assertEqual(pc.profile, "power-saver")
        pc.power(False)
        pc.step()
        self.assertEqual(pc.profile, "balanced")

    def test_unplugging_does_not_dim_the_screen_unless_asked(self):
        # thread 1580149101801111642: the screen went dimmer by itself on unplugging
        pc = Laptop(on_battery=True)
        self.assertEqual(pc.step(), "saver on")
        self.assertEqual(pc.profile, "power-saver")
        self.assertEqual(pc.brightness(), 400)

    def test_the_screen_is_a_little_dimmer_only_while_it_is_on_when_asked(self):
        pc = Laptop(on_battery=True, dims=True)
        pc.step()
        self.assertEqual(pc.brightness(), 280)
        pc.power(False)
        pc.step()
        self.assertEqual(pc.brightness(), 400)

    def test_dimming_can_be_switched_off(self):
        pc = Laptop(on_battery=True, dims=False)
        pc.step()
        self.assertEqual(pc.profile, "power-saver")
        self.assertEqual(pc.brightness(), 400)

    def test_a_screen_the_person_changed_is_not_put_back_over_them(self):
        pc = Laptop(on_battery=True, dims=True)
        pc.step()
        pc.put("sys/class/backlight/intel_backlight/brightness", "100")
        pc.power(False)
        pc.step()
        self.assertEqual(pc.brightness(), 100)

    def test_it_does_not_fight_the_person(self):
        pc = Laptop(on_battery=True)
        pc.step()
        pc.profile = "balanced"  # the person turned Energy saver off
        for _ in range(3):
            pc.step()
        self.assertEqual(pc.profile, "balanced")
        # until the charger has gone in and out again
        pc.power(False)
        pc.step()
        pc.power(True, 70)
        pc.step()
        self.assertEqual(pc.profile, "power-saver")

    def test_best_performance_is_respected_unless_the_battery_is_low(self):
        pc = Laptop(on_battery=True, profile="performance")
        pc.step()
        self.assertEqual(pc.profile, "performance")
        low = Laptop(on_battery=True, profile="performance", turn_on_at=20, level=15)
        low.step()
        self.assertEqual(low.profile, "power-saver")

    def test_a_level_waits_for_the_battery_to_get_there(self):
        pc = Laptop(on_battery=True, turn_on_at=20, level=60)
        pc.step()
        self.assertEqual(pc.profile, "balanced")
        pc.power(True, 19)
        pc.step()
        self.assertEqual(pc.profile, "power-saver")

    def test_never_means_never(self):
        pc = Laptop(on_battery=True, turn_on_at=0, level=3)
        pc.step()
        self.assertEqual(pc.profile, "balanced")

    def test_turning_the_rule_off_gives_the_mode_back(self):
        pc = Laptop(on_battery=True)
        pc.step()
        pc.configure(turn_on_at=0)
        pc.step()
        self.assertEqual(pc.profile, "balanced")

    def test_energy_saver_the_person_turned_on_stays_theirs(self):
        pc = Laptop(on_battery=True, profile="power-saver")
        pc.step()
        pc.power(False)
        pc.step()
        self.assertEqual(pc.profile, "power-saver")

    def test_a_desktop_without_a_power_daemon_or_battery_is_left_alone(self):
        pc = Laptop(on_battery=True)
        for p in (pc.root / "sys/class/power_supply/BAT0/capacity",):
            p.unlink()
        self.assertEqual(pc.step(), "charger")
        self.assertEqual(pc.profile, "balanced")

    def test_without_the_power_daemon_nothing_is_changed(self):
        pc = Laptop(on_battery=True)
        pc.put("no-daemon", "")
        self.assertEqual(pc.step(), "no power daemon")
        self.assertEqual(pc.profile, "balanced")
        self.assertNotIn("set-property", (pc.root / "calls").read_text())

    def test_damaged_files_do_not_stop_it(self):
        pc = Laptop(on_battery=True)
        (pc.home / "raye-settingsrc").write_bytes(b"\xff\xfe[EnergySaver\n=\x00\nTurnOnAt=0\n")
        pc.put("sys/class/backlight/intel_backlight/max_brightness", "none")
        self.assertEqual(pc.step(), "saver on")
        pc = Laptop(on_battery=True)
        pc.put("sys/class/power_supply/BAT0/capacity", "")
        self.assertEqual(pc.step(), "charger")

    def test_a_laptop_on_its_charger_asks_nobody_anything(self):
        pc = Laptop(on_battery=False)
        running = pc.start()
        try:
            time.sleep(1)
            self.assertIsNone(running.poll())
            self.assertFalse((pc.root / "calls").exists())
        finally:
            running.terminate()
            running.wait()

    def test_waiting_for_a_level_or_switched_off_asks_nobody_anything(self):
        for level in (20, 0):
            pc = Laptop(on_battery=True, level=80, turn_on_at=level)
            running = pc.start()
            try:
                time.sleep(1)
                self.assertIsNone(running.poll())
                self.assertFalse((pc.root / "calls").exists())
            finally:
                running.terminate()
                running.wait()

    def test_a_changed_setting_counts_at_once(self):
        pc = Laptop(on_battery=True, level=80, turn_on_at=0)
        running = pc.start()
        try:
            time.sleep(0.5)
            pc.configure(100)
            end = time.monotonic() + 10
            while pc.profile != "power-saver" and time.monotonic() < end:
                time.sleep(0.05)
            self.assertEqual(pc.profile, "power-saver")
        finally:
            running.terminate()
            running.wait()

    def test_the_service_decides_when_it_starts(self):
        pc = Laptop(on_battery=True)
        running = pc.start()
        try:
            end = time.monotonic() + 10
            while pc.profile != "power-saver" and time.monotonic() < end:
                time.sleep(0.05)
            self.assertEqual(pc.profile, "power-saver")
        finally:
            running.terminate()
            running.wait()

    def test_the_unit_runs_only_on_a_laptop_and_in_the_session(self):
        text = UNIT.read_text()
        self.assertIn("ConditionPathExistsGlob=/sys/class/power_supply/BAT*", text)
        self.assertIn("WantedBy=graphical-session.target", text)
        self.assertIn("ExecStart=/usr/libexec/raye-energy-saver", text)


if __name__ == "__main__":
    unittest.main()
