# SPDX-License-Identifier: GPL-3.0-or-later
"""Background apt work and restore-point bookkeeping never take CPU or disk
time from what the person is doing, and apt does not fetch every upgrade
behind Raye Update's back."""
import configparser
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
UPDATES = HERE.parent
RELEASE = UPDATES.parent
PATHS = UPDATES.parents[1] / "debian" / "raye-release-paths"
IDLE = {"Nice": "19", "CPUSchedulingPolicy": "idle", "IOSchedulingClass": "idle", "CPUWeight": "idle"}
DROPINS = {
    "release/updates/apt-daily.service.d/raye-background.conf":
        "usr/lib/systemd/system/apt-daily.service.d/raye-background.conf",
    "release/updates/apt-daily-upgrade.service.d/raye-background.conf":
        "usr/lib/systemd/system/apt-daily-upgrade.service.d/raye-background.conf",
    "release/snapshots/snapperd.service.d/raye-background.conf":
        "usr/lib/systemd/system/snapperd.service.d/raye-background.conf",
}


def shipped(source):
    for line in PATHS.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == source:
            return parts[0], parts[2]
    return None


def test_background_units_run_at_idle_priority():
    for source, target in DROPINS.items():
        cfg = configparser.ConfigParser(interpolation=None, strict=False)
        cfg.optionxform = str
        cfg.read_string((RELEASE.parent / source).read_text())
        assert dict(cfg["Service"]) == IDLE, source
        assert shipped(source) == ("raye-system", target), source


def test_apt_does_not_download_every_upgrade():
    text = (UPDATES / "21raye-periodic").read_text()
    values = dict(re.findall(r'^(APT::Periodic::[\w-]+)\s+"(\d+)";', text, re.M))
    # Raye Update downloads its own sets; unattended-upgrade fetches what it installs
    assert values["APT::Periodic::Download-Upgradeable-Packages"] == "0"
    assert values["APT::Periodic::Unattended-Upgrade"] == "1"


def test_tpm_check_runs_at_idle_priority():
    # each check unlocks the LUKS key slot through the TPM: 13 s of CPU and
    # 1 GB of memory at every start (argon2), measured 2026-12-18
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str
    cfg.read_string((RELEASE / "kernel" / "raye-tpm-status.service").read_text())
    service = cfg["Service"]
    for key, value in IDLE.items():
        assert service[key] == value, key


MORE_DROPINS = {
    "release/updates/raye-update.service.d/raye-background.conf":
        "usr/lib/systemd/system/raye-update.service.d/raye-background.conf",
    "release/updates/raye-store-catalog.service.d/raye-background.conf":
        "usr/lib/systemd/system/raye-store-catalog.service.d/raye-background.conf",
}


def test_update_check_and_store_catalog_at_idle_priority():
    # the 6-hourly look for updates took 10.4 s of CPU, the catalog 1-3.4 s
    for source, target in MORE_DROPINS.items():
        cfg = configparser.ConfigParser(interpolation=None, strict=False)
        cfg.optionxform = str
        cfg.read_string((RELEASE.parent / source).read_text())
        assert dict(cfg["Service"]) == IDLE, source
        assert shipped(source) == ("raye-system", target), source


def test_windows_components_look_at_idle_priority():
    # each look re-hashes about 100 MB (0.3 s of CPU) every 30 minutes; the
    # timer stays (a first start without network gets its runtimes soon)
    windows = RELEASE / "windows"
    unit = configparser.ConfigParser(interpolation=None, strict=False)
    unit.optionxform = str
    unit.read_string((windows / "raye-windows-components.service").read_text())
    for key, value in IDLE.items():
        assert unit["Service"][key] == value, key
