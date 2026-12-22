# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-hw-notice: which devices count as "does not work", and that one
device is spoken of once."""
import importlib.machinery
import importlib.util
import json
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True


@pytest.fixture()
def hw():
    loader = importlib.machinery.SourceFileLoader("raye_hw_notice", str(HERE / "raye-hw-notice"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("raye_hw_notice", loader))
    loader.exec_module(module)
    return module


def pci(sys_dir, slot, cls, driver=None, child=None):
    dev = sys_dir / "devices/pci0000:00" / slot
    dev.mkdir(parents=True)
    (dev / "class").write_text(cls + "\n")
    (dev / "modalias").write_text("pci:v000014E4d00004365sv00001028sd00000016bc02sc80i00\n")
    if driver:
        (dev / "driver").symlink_to(f"../../../bus/pci/drivers/{driver}")
    if child:
        (dev / child).mkdir(parents=True)
    bus = sys_dir / "bus/pci/devices"
    bus.mkdir(parents=True, exist_ok=True)
    (bus / slot).symlink_to(dev)
    return dev


def usb(sys_dir, name, cls, driver=None):
    bus = sys_dir / "bus/usb/devices"
    dev = bus / name
    dev.mkdir(parents=True)
    (dev / "bInterfaceClass").write_text(cls[0] + "\n")
    (dev / "bInterfaceSubClass").write_text(cls[1] + "\n")
    (dev / "bInterfaceProtocol").write_text(cls[2] + "\n")
    if driver:
        (dev / "driver").symlink_to("/x/" + driver)


def kinds(hw, root):
    return [(d.kind, d.path.name) for d in hw.broken(root)]


def test_wifi_card_without_a_network_is_broken(hw, tmp_path):
    pci(tmp_path, "0000:01:00.0", "0x028000")
    assert kinds(hw, tmp_path) == [("wifi", "0000:01:00.0")]


def test_wifi_card_held_by_a_bus_driver_only_is_broken(hw, tmp_path):
    pci(tmp_path, "0000:01:00.0", "0x028000", driver="bcma-pci-bridge", child="bcma0:0")
    assert kinds(hw, tmp_path) == [("wifi", "0000:01:00.0")]


@pytest.mark.parametrize("child", ["net/wlan0", "bcma0:1/net/wlan0"])
def test_working_network_card(hw, tmp_path, child):
    pci(tmp_path, "0000:01:00.0", "0x028000", driver="x", child=child)
    assert kinds(hw, tmp_path) == []


def test_card_given_to_a_virtual_machine_is_left_alone(hw, tmp_path):
    pci(tmp_path, "0000:01:00.0", "0x020000", driver="vfio-pci")
    pci(tmp_path, "0000:02:00.0", "0x030000", driver="vfio-pci")
    assert kinds(hw, tmp_path) == []


def test_graphics_card_needs_a_drm_device(hw, tmp_path):
    pci(tmp_path, "0000:00:02.0", "0x030000", driver="i915", child="drm/card0")
    pci(tmp_path, "0000:01:00.0", "0x030200")
    assert kinds(hw, tmp_path) == [("graphics", "0000:01:00.0")]


def test_sound_is_broken_only_when_the_pc_has_no_sound_card_at_all(hw, tmp_path):
    pci(tmp_path, "0000:00:1f.3", "0x040100")
    assert kinds(hw, tmp_path) == [("sound", "0000:00:1f.3")]
    (tmp_path / "class/sound/card0").mkdir(parents=True)
    assert kinds(hw, tmp_path) == []


def test_two_sound_chips_are_one_problem(hw, tmp_path):
    pci(tmp_path, "0000:00:1f.3", "0x040100")
    pci(tmp_path, "0000:01:00.1", "0x040300")
    assert [k for k, _ in kinds(hw, tmp_path)] == ["sound"]


def test_bluetooth_without_an_adapter(hw, tmp_path):
    usb(tmp_path, "1-7:1.0", ("e0", "01", "01"))
    assert kinds(hw, tmp_path) == [("bluetooth", "1-7:1.0")]
    (tmp_path / "class/bluetooth/hci0").mkdir(parents=True)
    assert kinds(hw, tmp_path) == []


def test_other_devices_without_a_driver_are_not_mentioned(hw, tmp_path):
    pci(tmp_path, "0000:00:14.2", "0x050000")
    pci(tmp_path, "0000:00:1f.0", "0x060100")
    usb(tmp_path, "1-3:1.0", ("ff", "00", "00"))
    assert kinds(hw, tmp_path) == []


def test_touchpad_without_a_driver(hw, tmp_path):
    for name, driver in (("i2c-ELAN0001:00", False), ("i2c-SYNA0002:00", True)):
        dev = tmp_path / "bus/i2c/devices" / name
        dev.mkdir(parents=True)
        (dev / "modalias").write_text("acpi:ELAN0001:PNP0C50:\n")
        if driver:
            (dev / "driver").symlink_to("/x/i2c_hid_acpi")
    assert kinds(hw, tmp_path) == [("touchpad", "i2c-ELAN0001:00")]


def test_an_empty_or_odd_sys_is_no_problem(hw, tmp_path):
    assert kinds(hw, tmp_path) == []
    (tmp_path / "bus/pci/devices/0000:00:00.0").mkdir(parents=True)
    assert kinds(hw, tmp_path) == []


def test_each_device_is_said_once_and_again_after_it_worked(hw, tmp_path):
    state = tmp_path / "state/hw.json"
    a = hw.Device("wifi", pathlib.Path("/sys/a"), "pci:A")
    b = hw.Device("sound", pathlib.Path("/sys/b"), "pci:B")
    assert hw.news([a], state) == [a]
    assert hw.news([a], state) == []
    assert hw.news([a, b], state) == [b]
    assert hw.news([b], state) == []
    assert hw.news([a, b], state) == [a]


def test_a_damaged_state_file_does_not_stop_the_notice(hw, tmp_path):
    state = tmp_path / "hw.json"
    state.write_text("{")
    a = hw.Device("wifi", pathlib.Path("/sys/a"), "pci:A")
    assert hw.news([a], state) == [a]
    assert json.loads(state.read_text()) == ["wifi pci:A"]


def test_a_driver_raye_has_asks_for_a_cable_instead_of_a_report(hw):
    words = hw.WORDS["en"]
    a = hw.Device("wifi", pathlib.Path("/sys/bus/pci/devices/0000:01:00.0"), "pci:A")
    title, body, key = hw.message(a, "Broadcom BCM4365", words, waiting={"0000:01:00.0"})
    assert "Wi-Fi" in title and "cable" in body and key == "wait"
    title, body, key = hw.message(a, "Broadcom BCM4365", words, waiting=set())
    assert "Broadcom BCM4365" in body and key == "report"


def test_the_report_has_no_addresses_serials_or_names(hw):
    text = hw.clean("iwlwifi 0000:01:00.0: address aa:bb:cc:dd:ee:ff\n"
                    "usb 1-3: SerialNumber: 12345\nraye-pc kernel: ok 192.168.1.7\n", "raye-pc")
    for secret in ("aa:bb:cc:dd:ee:ff", "12345", "raye-pc", "192.168.1.7"):
        assert secret not in text
    assert "0000:01:00.0" in text


def test_installed_and_started_with_the_desktop():
    paths = (HERE.parent.parent / "debian/raye-release-paths").read_text()
    assert "usr/libexec/raye-hw-notice" in paths
    assert "usr/lib/systemd/user/raye-hw-notice.service" in paths
    unit = (HERE / "raye-hw-notice.service").read_text()
    assert "ExecStart=/usr/libexec/raye-hw-notice" in unit
    assert "WantedBy=graphical-session.target" in unit
