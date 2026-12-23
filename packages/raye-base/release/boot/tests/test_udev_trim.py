# SPDX-License-Identifier: GPL-3.0-or-later
"""Shorter device rules, made from the installed ones."""
import os
import pathlib
import re
import subprocess

import pytest

BOOT = pathlib.Path(__file__).resolve().parent.parent
VM = """# On Hyper-V and Xen Virtual Machines we want to add memory and cpus as soon as they appear
ATTR{[dmi/id]sys_vendor}=="Xen", GOTO="vm_hotadd_apply"
GOTO="vm_hotadd_end"
LABEL="vm_hotadd_apply"
LABEL="vm_hotadd_end"
"""
USB = """# Part of usb-modeswitch-data
ACTION!="add|change", GOTO="modeswitch_rules_end"
KERNEL=="ttyUSB*", SYMLINK+="%c"
LABEL="modeswitch_rules_end"
"""
SYSTEMD = """# This file is part of systemd.
ACTION=="remove", GOTO="systemd_end"
SUBSYSTEM=="tty", KERNEL=="tty[a-zA-Z]*", TAG+="systemd"
SUBSYSTEM=="block", TAG+="systemd"
LABEL="systemd_end"
"""
MARK = "# Made by raye-udev-trim from /usr/lib/udev/rules.d, do not edit\n"


@pytest.fixture
def rules(tmp_path):
    stock = tmp_path / "usr/lib/udev/rules.d"
    stock.mkdir(parents=True)
    (stock / "40-vm-hotadd.rules").write_text(VM)
    (stock / "40-usb_modeswitch.rules").write_text(USB)
    return stock, tmp_path / "etc/udev/rules.d"


def trim(tmp_path, *args):
    subprocess.run(["sh", str(BOOT / "raye-udev-trim"), *args], check=True,
                   env={"PATH": os.environ["PATH"], "RAYE_ROOT": str(tmp_path)})


def test_devices_that_cannot_match_are_sent_past(tmp_path, rules):
    trim(tmp_path)
    trim(tmp_path)
    vm, usb = ((rules[1] / f).read_text().splitlines() for f in ("40-vm-hotadd.rules", "40-usb_modeswitch.rules"))
    assert vm == [MARK.strip(), VM.splitlines()[0], 'SUBSYSTEM!="memory|cpu", GOTO="vm_hotadd_end"', *VM.splitlines()[1:]]
    assert usb == [MARK.strip(), *USB.splitlines()[:2], 'DEVPATH!="*/usb*", GOTO="modeswitch_rules_end"', *USB.splitlines()[2:]]
    # ModemManager is not installed here
    assert sorted(p.name for p in rules[1].iterdir()) == ["40-usb_modeswitch.rules", "40-vm-hotadd.rules"]


def test_systemd_keeps_no_unit_for_a_port_or_drive_that_is_not_there(tmp_path, rules):
    (rules[0] / "99-systemd.rules").write_text(SYSTEMD)
    trim(tmp_path)
    made = (rules[1] / "99-systemd.rules").read_text().splitlines()
    assert made[1:3] == SYSTEMD.splitlines()[:2] and made[5:] == SYSTEMD.splitlines()[2:]
    assert made[3] == 'SUBSYSTEM=="tty", KERNEL=="ttyS[0-9]*", DRIVERS=="serial8250", ATTR{type}=="0", GOTO="systemd_end"'
    assert made[4] == 'SUBSYSTEM=="block", KERNEL=="loop[0-9]*", ENV{DEVTYPE}=="disk", TEST!="loop/backing_file", GOTO="systemd_end"'


def test_every_trimmed_file_is_watched_and_goes_with_the_package():
    debian = BOOT.parent.parent / "debian"
    names = re.findall(r"^trim (\S+)\.rules", (BOOT / "raye-udev-trim").read_text(), re.M)
    assert len(names) == 4
    watched = (debian / "raye-system.triggers").read_text()
    removed = re.search(r"for f in (.*99-systemd.*); do", (debian / "raye-system.postrm").read_text())[1].split()
    assert removed == names and [n for n in names if f"/{n}.rules\n" not in watched] == []


def test_an_update_of_the_list_reaches_the_copy(tmp_path, rules):
    trim(tmp_path)
    (rules[0] / "40-usb_modeswitch.rules").write_text(USB.replace("LABEL", '# a new modem\nLABEL'))
    trim(tmp_path)
    assert "# a new modem" in (rules[1] / "40-usb_modeswitch.rules").read_text()


def test_an_unknown_layout_keeps_the_stock_file(tmp_path, rules):
    trim(tmp_path)
    (rules[0] / "40-usb_modeswitch.rules").write_text(USB.replace('"add|change"', '"add"'))
    trim(tmp_path)
    assert not (rules[1] / "40-usb_modeswitch.rules").exists()


def test_a_file_somebody_made_stays(tmp_path, rules):
    rules[1].mkdir(parents=True)
    (rules[1] / "40-usb_modeswitch.rules").write_text("# mine\n")
    (rules[1] / "40-vm-hotadd.rules").symlink_to("/dev/null")
    trim(tmp_path)
    trim(tmp_path, "remove")
    assert (rules[1] / "40-usb_modeswitch.rules").read_text() == "# mine\n"
    assert (rules[1] / "40-vm-hotadd.rules").is_symlink()


def test_remove_takes_the_copies_away(tmp_path, rules):
    trim(tmp_path)
    trim(tmp_path, "remove")
    assert not list(rules[1].iterdir())


@pytest.mark.parametrize("args, stays", [
    (["upgrade", "1.1.0~dev6"], False),   # back to a version without them
    (["upgrade", "3.0.2"], True),
    (["upgrade", "1.1.0~dev8"], True),
    (["remove"], False),
])
def test_going_back_a_version_takes_the_copies_away(tmp_path, args, stays):
    script = (BOOT.parents[1] / "debian/raye-system.postrm").read_text().replace("#DEBHELPER#", "")
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "dpkg-divert").write_text("#!/bin/sh\n")
    (tools / "dpkg-divert").chmod(0o755)
    rules = tmp_path / "etc/udev/rules.d"
    rules.mkdir(parents=True)
    (rules / "99-systemd.rules").write_text(MARK + SYSTEMD)
    (rules / "40-vm-hotadd.rules").write_text("# mine\n")
    subprocess.run(["sh", "-c", script, "postrm", *args], check=True,
                   env={**os.environ, "DPKG_ROOT": str(tmp_path), "PATH": f"{tools}:{os.environ['PATH']}"})
    assert (rules / "99-systemd.rules").exists() is stays
    assert (rules / "40-vm-hotadd.rules").exists()
