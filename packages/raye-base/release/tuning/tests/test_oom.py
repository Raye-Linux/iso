# SPDX-License-Identifier: GPL-3.0-or-later
"""The early out-of-memory step: what systemd-oomd may close, and what never."""
import configparser
import pathlib
import re
import shutil
import subprocess

import pytest

BASE = pathlib.Path(__file__).resolve().parents[3]
OOM = BASE / "release" / "tuning" / "oom"
PATHS = (BASE / "debian" / "raye-release-paths").read_text()


def ini(name):
    cfg = configparser.ConfigParser()
    cfg.optionxform = str
    cfg.read_string((OOM / name).read_text())
    return cfg


def shipped(name):
    return re.search(rf"^(\S+)\s+release/tuning/oom/{re.escape(name)}\s+(\S+)$", PATHS, re.M).groups()


def test_only_the_programs_of_the_person_can_be_closed():
    # a full swap ignores the mark of a game (proved in a VM): only long waits count
    assert "ManagedOOMSwap" not in ini("app-slice.conf")["Slice"]
    assert ini("oomd.conf")["OOM"].get("SwapUsedLimit") is None
    assert ini("app-slice.conf")["Slice"]["ManagedOOMMemoryPressure"] == "kill"
    assert shipped("app-slice.conf") == ("raye-system", "usr/lib/systemd/user/app.slice.d/20-raye-oom.conf")
    # Ubuntu's own drop-in, 10-oomd-user-service-defaults.conf, is undone
    assert ini("user-service.conf")["Service"]["ManagedOOMMemoryPressure"] == "auto"
    package, target = shipped("user-service.conf")
    assert target == "usr/lib/systemd/system/user@.service.d/20-raye-oom.conf"
    killers = [f.name for f in OOM.iterdir() if re.search(r"^ManagedOOM\w+=kill", f.read_text(), re.M)]
    assert killers == ["app-slice.conf"]


def test_the_helpers_of_the_desktop_are_left_alone_and_programs_are_not():
    # helpers live in app.slice too; only app-*.service is a program somebody opened
    assert ini("helpers.conf")["Service"]["ManagedOOMPreference"] == "omit"
    assert shipped("helpers.conf") == ("raye-system", "usr/lib/systemd/user/service.d/20-raye-oom.conf")
    assert ini("programs.conf")["Service"]["ManagedOOMPreference"] == "none"
    assert shipped("programs.conf") == ("raye-system", "usr/lib/systemd/user/app-.service.d/20-raye-oom.conf")


def test_the_service_comes_with_the_base_system():
    control = (BASE / "debian" / "control").read_text()
    system = control[control.index("\nPackage: raye-system\n"):]
    assert "systemd-oomd" in system[:system.index("\nDescription:")]
    assert shipped("oomd.conf") == ("raye-system", "usr/lib/systemd/oomd.conf.d/20-raye.conf")


def test_dpkg_guards_its_terminal_and_never_fails_because_of_it():
    text = (OOM / "81raye-oom-guard").read_text()
    assert shipped("81raye-oom-guard") == ("raye-system", "etc/apt/apt.conf.d/81raye-oom-guard")
    assert "usr/libexec/raye-helper usr/libexec/raye-oom-guard" in (BASE / "debian" / "raye-system.links").read_text()
    if not shutil.which("apt-config"):
        pytest.skip("no apt here")
    out = subprocess.run(["apt-config", "-c", str(OOM / "81raye-oom-guard"), "dump"],
                         capture_output=True, text=True, check=True).stdout
    for when, word in (("Pre", "on"), ("Post", "off")):
        hook = re.search(rf'^DPkg::{when}-Invoke:: "(.*raye-oom-guard.*)";$', out, re.M).group(1)
        assert f"raye-oom-guard {word} || true" in hook
        assert subprocess.run(["sh", "-c", hook]).returncode == 0


def test_the_shader_limits_are_set_at_sign_in():
    links = (BASE / "debian" / "raye-desktop.links").read_text()
    assert "usr/libexec/raye-helper usr/lib/systemd/user-environment-generators/60-raye-shader-cache" in links
