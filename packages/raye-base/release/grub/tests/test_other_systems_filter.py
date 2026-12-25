# SPDX-License-Identifier: GPL-3.0-or-later
"""The filter in front of os-prober: which disks and which lines may reach
the start menu. /sys and /proc are folders of the test."""
import importlib.util
import os
import pathlib
import subprocess
from importlib.machinery import SourceFileLoader

import pytest

HERE = pathlib.Path(__file__).resolve().parent
OTHER = HERE.parent / "other-systems"
TOP = HERE.parent.parent.parent
PCI = "devices/pci0000:00/0000:00:17.0"


def load():
    loader = SourceFileLoader("raye_other_probe", str(OTHER / "probe"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Pc:
    """A PC made of folders: disk() and holder() add block devices."""

    def __init__(self, tmp, monkeypatch):
        self.sys = tmp / "sys"
        self.probe = load()
        self.numbers = {}
        self.mounts = []
        (self.sys / "class/block").mkdir(parents=True)
        monkeypatch.setattr(self.probe, "SYS", str(self.sys))
        monkeypatch.setattr(self.probe, "block_name", self.numbers.get)
        monkeypatch.setattr(self.probe, "mountinfo", lambda: list(self.mounts))

    def _add(self, where, name):
        path = self.sys / where / "block" / name
        path.mkdir(parents=True)
        (self.sys / "class/block" / name).symlink_to(path)
        self.numbers["/dev/" + name] = name
        return path

    def disk(self, where, name, parts=(), removable="0"):
        path = self._add(where, name)
        (path / "removable").write_text(removable + "\n")
        for part in parts:
            (path / part).mkdir()
            (path / part / "partition").write_text("1\n")
            (self.sys / "class/block" / part).symlink_to(path / part)
            self.numbers["/dev/" + part] = part
        return path

    def holder(self, name, *below):
        path = self._add("devices/virtual", name)
        (path / "slaves").mkdir()
        for b in below:
            (path / "slaves" / b).symlink_to((self.sys / "class/block" / b).resolve())
        return path

    def fixed(self, name):
        return self.probe.fixed("/dev/" + name)


@pytest.fixture
def pc(tmp_path, monkeypatch):
    return Pc(tmp_path, monkeypatch)


def test_fixed_internal_disks_pass(pc):
    pc.disk(PCI + "/ata1/host0/target0:0:0/0:0:0:0", "sda", ["sda1"])
    pc.disk("devices/pci0000:00/0000:00:1d.0/0000:01:00.0/nvme/nvme0", "nvme0n1", ["nvme0n1p1"])
    pc.disk("devices/pci0000:00/0000:00:05.0/virtio2/host2/target2:0:0/2:0:0:0", "sdv", ["sdv1"])
    pc.disk("devices/LNXSYSTM:00/LNXSYBUS:00/ACPI0004:00/VMBUS:00/f8b3781a/host1/target1:0:0/1:0:0:0", "sdh", ["sdh1"])
    for name in ("sda", "sda1", "nvme0n1p1", "sdv1", "sdh1"):
        assert pc.fixed(name), name


def test_disks_a_person_plugs_in_do_not_pass(pc):
    pc.disk("devices/pci0000:00/0000:00:14.0/usb2/2-1/2-1:1.0/host6/target6:0:0/6:0:0:0", "sdb", ["sdb1"])
    pc.disk(PCI + "/ata2/host1/target1:0:0/1:0:0:0", "sdc", ["sdc1"], removable="1")
    pc.disk(PCI + "/ata3/host2/target2:0:0/2:0:0:0", "sr0", removable="1")
    pc.disk("devices/virtual", "loop0", ["loop0p1"])
    pc.disk("devices/virtual", "nbd0", ["nbd0p1"])
    pc.disk("devices/virtual", "zram0")
    pc.disk("devices/platform/host3/session1/target3:0:0/3:0:0:0", "sdd", ["sdd1"])
    pc.disk("devices/pci0000:00/0000:00:03.0/host4/rport-4:0-1/target4:0:0/4:0:0:0", "sde", ["sde1"])
    pc.disk("devices/pci0000:00/0000:00:04.0/0000:05:00.0/fw0/fw0.0/host5/target5:0:0/5:0:0:0", "sdf", ["sdf1"])
    pc.disk("devices/virtual/nvme-fabrics/ctl/nvme9", "nvme9n1", ["nvme9n1p1"])
    for name in ("sdb1", "sdc1", "sr0", "loop0", "loop0p1", "nbd0p1", "zram0", "sdd1", "sde1", "sdf1", "nvme9n1p1"):
        assert not pc.fixed(name), name


def test_a_thunderbolt_disk_does_not_pass(pc):
    where = "devices/pci0000:00/0000:00:07.0/0000:20:00.0/0000:21:00.0/nvme/nvme3"
    pc.disk(where, "nvme3n1", ["nvme3n1p1"])
    assert pc.fixed("nvme3n1p1")
    (pc.sys / "devices/pci0000:00/0000:00:07.0/0000:20:00.0/removable").write_text("removable\n")
    assert not pc.fixed("nvme3n1p1")


def test_soldered_flash_passes_and_a_memory_card_does_not(pc):
    for name, kind in (("mmcblk0", "MMC"), ("mmcblk1", "SD")):
        card = "devices/platform/80860F14:00/mmc_host/%s/card" % name
        disk = pc.disk(card, name, [name + "p1"])
        (disk / "device").symlink_to(pc.sys / card)
        (pc.sys / card / "type").write_text(kind + "\n")
    assert pc.fixed("mmcblk0p1")
    assert not pc.fixed("mmcblk1p1")


def test_an_nvme_disk_with_several_paths_goes_by_its_controllers(pc):
    head = "devices/virtual/nvme-subsystem/nvme-subsys0"
    pc.disk(head, "nvme0n1", ["nvme0n1p1"])
    real = pc.sys / "devices/pci0000:00/0000:00:1d.0/0000:01:00.0/nvme/nvme0"
    real.mkdir(parents=True)
    assert not pc.fixed("nvme0n1p1")
    (pc.sys / head / "nvme0").symlink_to(real)
    assert pc.fixed("nvme0n1p1")
    far = pc.sys / "devices/virtual/nvme-fabrics/ctl/nvme1"
    far.mkdir(parents=True)
    (pc.sys / head / "nvme1").symlink_to(far)
    assert not pc.fixed("nvme0n1p1")


def test_encrypted_lvm_and_raid_go_by_the_disks_below(pc):
    pc.disk(PCI + "/ata1/host0/target0:0:0/0:0:0:0", "sda", ["sda1", "sda2"])
    pc.disk("devices/pci0000:00/0000:00:14.0/usb1/1-1/host6/target6:0:0/6:0:0:0", "sdb", ["sdb1"])
    pc.disk("devices/virtual", "loop0", ["loop0p1"])
    pc.holder("dm-0", "sda2")
    pc.holder("dm-1", "dm-0")
    pc.holder("md0", "sda1", "sdb1")
    pc.holder("dm-2", "loop0p1")
    pc.holder("dm-3")
    assert pc.fixed("dm-0") and pc.fixed("dm-1")
    assert not pc.fixed("md0") and not pc.fixed("dm-2") and not pc.fixed("dm-3")


def test_the_disk_raye_starts_from_passes_even_on_usb(pc):
    pc.disk("devices/pci0000:00/0000:00:14.0/usb2/2-1/host6/target6:0:0/6:0:0:0", "sdb", ["sdb1", "sdb2", "sdb3"])
    pc.disk("devices/pci0000:00/0000:00:14.0/usb2/2-2/host7/target7:0:0/7:0:0:0", "sdc", ["sdc1"])
    pc.holder("dm-0", "sdb2")
    pc.mounts = [("/", "btrfs", "/dev/dm-0"), ("/media/a/x", "vfat", "/dev/sdc1")]
    assert pc.fixed("sdb3")
    assert not pc.fixed("sdc1")


def test_a_link_in_an_open_folder_does_not_pass(pc):
    pc.disk(PCI + "/ata1/host0/target0:0:0/0:0:0:0", "sda", ["sda1"])
    assert pc.fixed("sda1")
    for name in ("/dev/shm/x", "/dev/shm/../sda1", "/dev/mapper/../shm/x", "/dev/mqueue/x"):
        pc.numbers[name] = "sda1"
        assert not pc.probe.fixed(name), name


def test_what_is_not_a_known_device_does_not_pass(pc):
    for name in ("/dev/nothing", "", "btrfs", "/etc/passwd", "/dev/../etc/passwd"):
        assert not pc.probe.fixed(name)


@pytest.fixture
def lines(monkeypatch):
    probe = load()
    monkeypatch.setattr(probe, "fixed", lambda d: d in ("/dev/sda1", "/dev/sda2", "/dev/mapper/vg-root"))
    return probe


@pytest.mark.parametrize("line", [
    "/dev/sda1@/EFI/Microsoft/Boot/bootmgfw.efi:Windows Boot Manager:Windows:efi",
    "/dev/sda1@/efi/Microsoft/Boot/bootmgfw.efi:Windows Boot Manager:Windows1:efi",
    "/dev/sda1:Windows 10:Windows:chain",
    "/dev/sda2:Debian GNU/Linux 13 (trixie):Debian:linux",
    "/dev/mapper/vg-root:Ubuntu 26.04 LTS (26.04):Ubuntu:linux",
    "/dev/sda2:Mac OS X:MacOSX:macosx",
])
def test_ordinary_systems_go_through_unchanged(lines, line):
    assert lines.system_line(line) == line


@pytest.mark.parametrize("line", [
    "/dev/sdb1:Debian:Debian:linux",
    "/dev/loop0p1@/EFI/Microsoft/Boot/bootmgfw.efi:Windows Boot Manager:Windows:efi",
    "/dev/sda1@/EFI/a;b/x.efi:W:W:efi",
    "/dev/sda1@/EFI/a}b/x.efi:W:W:efi",
    "/dev/sda1@/EFI/a b/x.efi:W:W:efi",
    "/dev/sda1@/EFI/x.efi:W:W:chain",
    "/dev/sda1:W:W:efi",
    "/dev/sda2:X:Y:linux:btrfs:u:s",
    "/dev/sda2:X:Y:other",
    "/dev/sda2:X\" { true; }:Y:minix",
    "/dev/sda2:X",
    "",
])
def test_other_disks_and_unusual_lines_are_left_out(lines, line):
    assert lines.system_line(line) is None


def test_a_name_keeps_its_letters_and_loses_its_escapes(lines):
    assert lines.system_line("/dev/sda2:Système d'Éli\\n/dev/x\x07:L:linux") == "/dev/sda2:Système d'Élin/dev/x:L:linux"


@pytest.mark.parametrize("params", [
    "root=UUID=3e6be9de-8139-11d1-9106-a43f08d823a6 ro quiet splash $vt_handoff",
    "root=/dev/mapper/vg-root ro rd.luks.name=aa-bb=root cryptdevice=UUID=aa:root resume=/dev/sda3",
    "root=/dev/sda2 rw video=HDMI-A-1:1920x1080@60 acpi_osi=! acpi_osi=\"Windows 2015\" ${extra}",
    "root=/dev/sda2 acpi_osi=\\\"Windows\\\" module_blacklist=a,b 'quoted; words'",
    "root=/dev/sda2 ro recovery nomodeset dis_ucode_ldr",
    "",
])
def test_ordinary_kernel_options_go_through_unchanged(lines, params):
    line = "/dev/sda2:/dev/sda1:Debian, with Linux 6.12:/boot/vmlinuz-6.12.1~rc1+deb13:/boot/ucode.img /boot/initrd.img-6.12:" + params
    assert lines.kernel_line(line) == line


@pytest.mark.parametrize("line", [
    "/dev/sda2:/dev/sdb1::/vmlinuz::ro",
    "/dev/sdb1:/dev/sda2::/vmlinuz::ro",
    "/dev/sda2:/dev/sda2::/vm;linuz::ro",
    "/dev/sda2:/dev/sda2::/vm'linuz::ro",
    "/dev/sda2:/dev/sda2::vmlinuz::ro",
    "/dev/sda2:/dev/sda2::/vmlinuz:/i;x:ro",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro ; }",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro^;^}",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro } menuentry z {",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro \"open",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro 'open",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro 'a' recovery 'b;c'",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro \\n}",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro \\\\\"",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro \"${\"",
    "/dev/sda2:/dev/sda2::/vmlinuz::ro\r}",
    pytest.param("/dev/sda2:/dev/sda2::/vmlinuz::" + "a" * 9000, id="too long"),
    "/dev/sda2:/dev/sda2:t",
])
def test_unusual_kernel_lines_are_left_out(lines, line):
    assert lines.kernel_line(line) is None


def test_only_mounts_that_could_mislead_the_search_are_taken_away():
    probe = load()
    mounts = [("/", "btrfs", "/dev/sda3"), ("/mnt/win", "fuseblk", "/dev/sda2"),
              ("/media/a/DATA", "ext4", "/dev/sda5"), ("/media/a/My disk", "ext4", "/dev/sda6"),
              ("/media/a/$(x)", "vfat", "/dev/sdb1"), ("/home/a/m", "fuse.sshfs", "/dev/sda5"),
              ("/home/a/n", "fuse", "/dev/sda5"), ("/home/a/o o", "fuse.sshfs", "a@b:/")]
    assert [m[0] for m in probe.misleading(mounts)] == [
        "/media/a/My disk", "/media/a/$(x)", "/home/a/m", "/home/a/n"]


def test_mountinfo_is_read_with_its_escapes():
    probe = load()
    text = "36 35 98:0 / /media/a/My\\040disk\\134 rw,noatime shared:1 - ext4 /dev/sda6 rw\nbroken\n"
    assert probe.parse_mountinfo(text) == [("/media/a/My disk\\", "ext4", "/dev/sda6")]


def names(tmp, *args):
    return subprocess.run(["sh", str(OTHER / "ls"), *args], capture_output=True, text=True, cwd=tmp)


def test_ls_lists_plain_names_only(tmp_path):
    good = tmp_path / "vmlinuz-6.12.1~rc1+deb13"
    bad = [tmp_path / n for n in ("vmlinuz-1$(id)", "vmlinuz-1;x", "vmlinuz 2", "vmlinuz\n3", "vmlinuz`4`")]
    for f in [good] + bad:
        f.write_text("")
    out = names(tmp_path, "-vr", *map(str, [good] + bad))
    assert out.stdout == str(good) + "\n"
    # nothing left: never the current folder instead
    assert names(tmp_path, "-vr", str(bad[0])).stdout == ""
    assert names(tmp_path).stdout == ""
    # a whole folder, as Ubuntu's item_in_dir asks
    assert good.name in names(tmp_path, "-1", str(tmp_path)).stdout.split("\n")


def test_the_menu_uses_the_filter_and_the_package_ships_it():
    paths = [l.split() for l in (TOP / "debian/raye-release-paths").read_text().splitlines()]
    base = "release/grub/other-systems/"
    for name, dest in (("probe", "usr/libexec/raye-other-systems/probe"),
                       ("os-prober", "usr/libexec/raye-other-systems/os-prober"),
                       ("linux-boot-prober", "usr/libexec/raye-other-systems/linux-boot-prober"),
                       ("ls", "usr/libexec/raye-other-systems/names/ls"),
                       ("65-raye-other-systems.cfg", "etc/default/grub.d/65-raye-other-systems.cfg")):
        assert ["raye-system", base + name, dest] in paths
        assert os.access(OTHER / name, os.X_OK) == (not name.endswith(".cfg"))
    out = subprocess.run(["sh", "-ec", '. "$1"; echo "$PATH"', "sh", str(OTHER / "65-raye-other-systems.cfg")],
                         env={"PATH": "/usr/sbin:/usr/bin"}, capture_output=True, text=True)
    assert out.stdout == "/usr/libexec/raye-other-systems:/usr/sbin:/usr/bin\n"
    postinst = (TOP / "debian/raye-system.postinst").read_text()
    for name in ("32_raye_other_systems", "65-raye-other-systems.cfg", "raye-other-systems/probe"):
        assert name in postinst
