# SPDX-License-Identifier: GPL-3.0-or-later
"""Raye 3.0 performance profile: dirty writeback limits, VFS cache pressure,
NMI watchdog off, NVMe/SSD/HDD I/O scheduler udev rules, and idle-priority
background maintenance drop-ins."""
import configparser
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
TUNING = HERE.parent
BASE = TUNING.parents[1]
PATHS = (BASE / "debian" / "raye-release-paths").read_text()

IDLE = {
    "Nice": "19",
    "CPUSchedulingPolicy": "idle",
    "IOSchedulingClass": "idle",
    "CPUWeight": "idle",
}


def sysctl_map():
    text = (TUNING / "90-raye.conf").read_text()
    return dict(
        re.findall(r"^-?([A-Za-z0-9_./-]+)\s*=\s*(.+?)\s*$", text, re.M)
    )


def test_dirty_writeback_and_latency_sysctls():
    s = sysctl_map()
    assert int(s["vm.dirty_bytes"]) == 268435456
    assert int(s["vm.dirty_background_bytes"]) == 67108864
    assert int(s["vm.dirty_background_bytes"]) < int(s["vm.dirty_bytes"])
    assert int(s["vm.dirty_writeback_centisecs"]) == 1500
    assert int(s["vm.vfs_cache_pressure"]) == 50
    assert s["kernel.nmi_watchdog"] == "0"
    assert s["vm.swappiness"] == "150"
    assert s["vm.page-cluster"] == "0"


def test_iosched_rules_cover_nvme_ssd_and_hdd():
    rules = (TUNING / "60-raye-iosched.rules").read_text()
    lines = [l.strip() for l in rules.splitlines() if l.strip() and not l.startswith("#")]
    # NVMe always gets none (never adios)
    assert any('nvme[0-9]*n[0-9]*' in l and 'ATTR{queue/scheduler}="none"' in l for l in lines)
    assert not any('nvme' in l and 'ATTR{queue/scheduler}="adios"' in l for l in lines)
    # Non-NVMe SATA/eMMC SSDs get adios with mq-deadline fallback
    assert any('sd[a-z]*|mmcblk[0-9]*' in l and 'ATTR{queue/rotational}=="0"' in l and 'ATTR{queue/scheduler}="adios"' in l for l in lines)
    assert any('sd[a-z]*|mmcblk[0-9]*' in l and 'ATTR{queue/rotational}=="0"' in l and 'ATTR{queue/scheduler}="mq-deadline"' in l for l in lines)
    # Spinning disks get bfq, asked for by name: it is a module on our kernels
    # and Ubuntu's, so the list of schedulers does not show it before
    hdd = [l for l in lines if 'ATTR{queue/rotational}=="1"' in l]
    assert len(hdd) == 1
    assert 'ATTR{queue/scheduler}="bfq"' in hdd[0]
    assert 'ATTR{queue/scheduler}==' not in hdd[0] and 'ATTR{queue/scheduler}!=' not in hdd[0]


def test_usb_sticks_that_say_they_spin_are_left_alone():
    rules = (TUNING / "60-raye-iosched.rules").read_text()
    hdd = [l for l in rules.splitlines() if not l.startswith("#") and 'rotational}=="1"' in l]
    assert all('ATTR{removable}=="0"' in l for l in hdd)


def test_one_place_decides_the_congestion_control():
    # the kernel's own default (bbr3) on the Raye kernel, the unit elsewhere
    assert "net.ipv4.tcp_congestion_control" not in sysctl_map()
    assert sysctl_map()["net.core.default_qdisc"] == "fq"


def test_background_maintenance_dropins_run_at_idle_priority():
    system_units = (
        "fwupd-refresh.service.d/raye-background.conf",
        "man-db.service.d/raye-background.conf",
        "fstrim.service.d/raye-background.conf",
        "snapper-cleanup.service.d/raye-background.conf",
    )
    for rel in system_units:
        path = TUNING / "background" / rel
        assert path.is_file(), rel
        cfg = configparser.ConfigParser(interpolation=None, strict=False)
        cfg.optionxform = str
        cfg.read_string(path.read_text())
        assert dict(cfg["Service"]) == IDLE, rel
    assert "release/tuning/background/*.d/*.conf" in PATHS

    baloo = TUNING / "user" / "kde-baloo.service.d" / "raye-background.conf"
    assert baloo.is_file()
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str
    cfg.read_string(baloo.read_text())
    assert dict(cfg["Service"]) == IDLE
    assert "release/tuning/user/kde-baloo.service.d/raye-background.conf" in PATHS
