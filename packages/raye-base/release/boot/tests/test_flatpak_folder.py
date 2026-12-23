# SPDX-License-Identifier: GPL-3.0-or-later
"""Flatpak's apps are in the menus without starting Flatpak at each start."""
import os
import pathlib
import re
import subprocess

import pytest

BOOT = pathlib.Path(__file__).resolve().parent.parent
PATHS = (BOOT.parent.parent / "debian" / "raye-release-paths").read_text()
SHARE = "/var/lib/flatpak/exports/share"


def flatpak_env(tmp_path, dirs=None, conf=False, installed=True):
    real, confs = tmp_path / "flatpak-env", tmp_path / "installations.d"
    confs.mkdir()
    if conf:
        (confs / "games.conf").write_text("")
    if installed:
        real.write_text("#!/bin/sh\necho asked flatpak\n")
        real.chmod(0o755)
    env = {"PATH": os.environ["PATH"], "RAYE_FLATPAK_ENV": str(real), "RAYE_FLATPAK_CONF": str(confs)}
    if dirs is not None:
        env["XDG_DATA_DIRS"] = dirs
    return subprocess.run(["sh", str(BOOT / "60-flatpak-system-only")], env=env, check=True, capture_output=True, text=True).stdout


# the expected lines are what flatpak 1.16 itself printed for the same input
@pytest.mark.parametrize("dirs, expected", [
    (None, f"XDG_DATA_DIRS={SHARE}:/usr/local/share/:/usr/share/\n"),
    ("", f"XDG_DATA_DIRS={SHARE}:/usr/local/share/:/usr/share/\n"),
    ("/usr/share", f"XDG_DATA_DIRS={SHARE}:/usr/share\n"),
    (f"/a:{SHARE}:/b", f"XDG_DATA_DIRS=/a:{SHARE}:/b\n"),
])
def test_flatpak_apps_stay_in_the_menus(tmp_path, dirs, expected):
    assert flatpak_env(tmp_path, dirs) == expected


def test_flatpak_answers_for_extra_installations(tmp_path):
    assert flatpak_env(tmp_path, conf=True) == "asked flatpak\n"


def test_nothing_without_flatpak(tmp_path):
    assert flatpak_env(tmp_path, installed=False) == ""


def test_it_reaches_the_installed_system():
    assert re.search(r"(?m)^raye-system +release/boot/60\-flatpak\-system\-only +etc/systemd/system\-environment\-generators/60\-flatpak\-system\-only$", PATHS)
