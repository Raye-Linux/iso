# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for AC power Intel/AMD CPU energy_performance_preference (EPP) tuning."""
import importlib.machinery
import importlib.util
import pathlib
import shutil
import subprocess

HERE = pathlib.Path(__file__).resolve().parent
BASE = HERE.parents[2]
POWER_DIR = BASE / "release" / "power"
TOOL = POWER_DIR / "raye-power-tune"
AC_EPP_SERVICE = POWER_DIR / "raye-ac-epp.service"
AC_EPP_LOGIN_SERVICE = POWER_DIR / "raye-ac-epp-login.service"
AC_EPP_RULES = POWER_DIR / "50-raye-ac-epp.rules"
PATHS = (BASE / "debian" / "raye-release-paths").read_text()


def load_tune():
    loader = importlib.machinery.SourceFileLoader("raye_power_tune_epp", str(TOOL))
    spec = importlib.util.spec_from_loader("raye_power_tune_epp", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def make_cpu_tree(root, cpus=2, epp="balance_performance",
                  avail="default performance balance_performance balance_power power",
                  chassis="10", battery=True, ac_online="1"):
    def put(rel, val):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(val + "\n")

    put("sys/class/dmi/id/chassis_type", chassis)
    if battery:
        put("sys/class/power_supply/BAT0/type", "Battery")
        put("sys/class/power_supply/BAT0/status", "Charging" if ac_online == "1" else "Discharging")
        put("sys/class/power_supply/AC/type", "Mains")
        put("sys/class/power_supply/AC/online", ac_online)
    for i in range(cpus):
        put(f"sys/devices/system/cpu/cpu{i}/cpufreq/energy_performance_preference", epp)
        put(f"sys/devices/system/cpu/cpu{i}/cpufreq/energy_performance_available_preferences", avail)
    return put


def fake_ppd(profile="balanced"):
    def _run(cmd, **kwargs):
        if cmd[:2] == ["powerprofilesctl", "get"]:
            return subprocess.CompletedProcess(cmd, 0, profile + "\n", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return _run


def test_laptop_ac_sets_epp_performance_and_battery_restores(tmp_path):
    tune = load_tune()
    tune.ROOT = str(tmp_path)
    tune._have = lambda prog: True
    put = make_cpu_tree(tmp_path, cpus=2, epp="balance_performance", ac_online="1")

    assert tune.apply(fake_ppd("balanced")) == "charger"
    for i in range(2):
        got = (tmp_path / f"sys/devices/system/cpu/cpu{i}/cpufreq/energy_performance_preference").read_text().strip()
        assert got == "performance"

    # Unplugging restores balance_performance cleanly
    put("sys/class/power_supply/AC/online", "0")
    put("sys/class/power_supply/BAT0/status", "Discharging")
    assert tune.apply(fake_ppd("balanced")) == "battery"
    for i in range(2):
        got = (tmp_path / f"sys/devices/system/cpu/cpu{i}/cpufreq/energy_performance_preference").read_text().strip()
        assert got == "balance_performance"


def test_desktop_on_ac_gets_performance_epp(tmp_path):
    tune = load_tune()
    tune.ROOT = str(tmp_path)
    tune._have = lambda prog: True
    make_cpu_tree(tmp_path, cpus=2, epp="balance_performance", chassis="3", battery=False)

    assert tune.apply_epp(fake_ppd("balanced")) == "ac-performance"
    for i in range(2):
        got = (tmp_path / f"sys/devices/system/cpu/cpu{i}/cpufreq/energy_performance_preference").read_text().strip()
        assert got == "performance"


def test_respects_power_profiles_daemon_power_saver(tmp_path):
    tune = load_tune()
    tune.ROOT = str(tmp_path)
    tune._have = lambda prog: True
    make_cpu_tree(tmp_path, cpus=2, epp="power", ac_online="1")

    # Never fight power-saver mode
    assert tune.apply_epp(fake_ppd("power-saver")) == "power-saver"
    for i in range(2):
        got = (tmp_path / f"sys/devices/system/cpu/cpu{i}/cpufreq/energy_performance_preference").read_text().strip()
        assert got == "power"


def test_leaves_explicit_power_epp_and_off_switch_alone(tmp_path):
    tune = load_tune()
    tune.ROOT = str(tmp_path)
    tune._have = lambda prog: True
    put = make_cpu_tree(tmp_path, cpus=1, epp="balance_power", ac_online="1")

    # Even if ppd reports balanced, do not clobber explicit balance_power/power
    tune.apply_epp(fake_ppd("balanced"))
    epp_file = tmp_path / "sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference"
    assert epp_file.read_text().strip() == "balance_power"

    # With balance_performance -> performance, opt-out restores balance_performance
    put("sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference", "balance_performance")
    tune.apply_epp(fake_ppd("balanced"))
    assert epp_file.read_text().strip() == "performance"
    put("etc/raye/power-tune.off", "")
    assert tune.apply_epp(fake_ppd("balanced")) == "off"
    assert epp_file.read_text().strip() == "balance_performance"


def test_reapplies_performance_when_state_already_recorded_but_sysfs_was_reset(tmp_path):
    tune = load_tune()
    tune.ROOT = str(tmp_path)
    tune._have = lambda prog: True
    put = make_cpu_tree(tmp_path, cpus=2, epp="balance_performance", ac_online="1")

    # First pass (e.g. at boot): applies performance and records state.json
    assert tune.apply_epp(fake_ppd("balanced")) == "ac-performance"
    state = tune.load_state()
    assert len(state["epp_changed"]) == 2

    # Simulate power-profiles-daemon / PowerDevil resetting sysfs on login
    for i in range(2):
        put(f"sys/devices/system/cpu/cpu{i}/cpufreq/energy_performance_preference", "balance_performance")

    # Second pass must re-apply performance WITHOUT duplicating state["epp_changed"]
    assert tune.apply_epp(fake_ppd("balanced")) == "ac-performance"
    for i in range(2):
        got = (tmp_path / f"sys/devices/system/cpu/cpu{i}/cpufreq/energy_performance_preference").read_text().strip()
        assert got == "performance"
    state_after = tune.load_state()
    assert len(state_after["epp_changed"]) == 2

    # Unplugging still restores balance_performance cleanly
    put("sys/class/power_supply/AC/online", "0")
    put("sys/class/power_supply/BAT0/status", "Discharging")
    assert tune.apply_epp(fake_ppd("balanced")) == "battery"
    for i in range(2):
        got = (tmp_path / f"sys/devices/system/cpu/cpu{i}/cpufreq/energy_performance_preference").read_text().strip()
        assert got == "balance_performance"
    assert tune.load_state()["epp_changed"] == []


def test_ac_epp_service_is_shipped_after_ppd():
    text = AC_EPP_SERVICE.read_text()
    assert "After=power-profiles-daemon.service" in text
    assert "ExecStart=/usr/libexec/raye-power-tune epp" in text
    assert "release/power/raye-ac-epp.service" in PATHS


def test_login_reapply_unit_and_polkit_rule():
    login = AC_EPP_LOGIN_SERVICE.read_text()
    assert "After=graphical-session.target plasma-powerdevil.service" in login
    assert "systemctl --no-ask-password start raye-ac-epp.service" in login
    assert "release/power/raye-ac-epp-login.service" in PATHS
    assert "release/power/50-raye-ac-epp.rules" in PATHS

    rules = AC_EPP_RULES.read_text()
    assert "if (!subject.local || !subject.active)" in rules
    assert 'action.lookup("unit") == "raye-ac-epp.service"' in rules
    assert 'action.lookup("verb") == "start"' in rules

    node = shutil.which("node")
    if node:
        script = """
const fs = require("fs");
let rule;
global.polkit = { addRule: f => rule = f, Result: { YES: "yes", NOT_HANDLED: "nh" } };
eval(fs.readFileSync(process.argv[1], "utf8"));
const ask = (id, unit, verb, local, active) =>
    rule({ id, lookup: k => ({ unit, verb })[k] }, { local, active });
const out = [
    ask("org.freedesktop.systemd1.manage-units", "raye-ac-epp.service", "start", true, true),
    ask("org.freedesktop.systemd1.manage-units", "raye-ac-epp.service", "stop", true, true),
    ask("org.freedesktop.systemd1.manage-units", "ssh.service", "start", true, true),
    ask("org.freedesktop.systemd1.manage-units", "raye-ac-epp.service", "start", true, false),
    ask("org.freedesktop.systemd1.manage-units", "raye-ac-epp.service", "start", false, true),
];
console.log(out.join(" "));
"""
        out = subprocess.run(
            [node, "-e", script, str(AC_EPP_RULES)],
            capture_output=True, text=True, check=True,
        ).stdout.split()
        assert out == ["yes", "nh", "nh", "nh", "nh"]
