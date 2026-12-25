# SPDX-License-Identifier: GPL-3.0-or-later
"""32_raye_other_systems: the other Linux systems os-prober does not see.

os-prober reads a Linux root to find its kernels. On btrfs with
subvolumes (Raye, Fedora, openSUSE) it finds nothing, and a Raye
installed next to such a system dropped it from every menu (D6, install
test 5). Every one of those systems has its own boot loader on an EFI
partition: the entry starts that loader, which shows the system's own
menu. Here the EFI partitions are folders and lsblk, os-prober and
findmnt are stand-ins.
"""
import os
import pathlib
import shutil
import subprocess

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "32_raye_other_systems"
TOP = HERE.parent.parent.parent
PATHS = TOP / "debian" / "raye-release-paths"

ESP = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
LINUX = "0fc63daf-8483-4772-8e79-3d69d8477de4"


def write(path, text, mode=0o755):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)


def run(tmp, parts, esps, own="/dev/sda1", prober="", efi=True, env=None):
    """parts: lsblk rows (NAME PARTTYPE FSTYPE UUID LABEL); esps: node ->
    {relative path: text}, the files on each EFI partition."""
    bin_ = tmp / "bin"
    rows = "\n".join(" ".join(p) for p in parts)
    write(bin_ / "lsblk", "#!/bin/sh\ncat <<'R'\n%s\nR\n" % rows)
    write(bin_ / "findmnt", "#!/bin/sh\necho %s\n" % own)
    write(bin_ / "raye-disk-check", "#!/bin/sh\ncase \"$1 $2\" in \"fixed $PLUGGED\") exit 1 ;; \"fixed \"*) exit 0 ;; esac\nexit 2\n")
    write(bin_ / "os-prober", "#!/bin/sh\necho prober >> \"$TRACE\"\ncat <<'R'\n%s\nR\n" % prober)
    root = tmp / "esps"
    for node, files in esps.items():
        for rel, text in files.items():
            write(root / node.split("/")[-1] / rel, text, 0o644)
    sysefi = tmp / "sysefi"
    if efi:
        sysefi.mkdir(exist_ok=True)
    e = dict(os.environ, PATH="%s:%s" % (bin_, os.environ["PATH"]),
             RAYE_OTHER_ESPS=str(root), RAYE_OTHER_EFI=str(sysefi), TRACE=str(tmp / "trace"),
             RAYE_OTHER_CHECK="raye-disk-check", PLUGGED="/dev/none",
             GRUB_TIMEOUT="0", GRUB_DISABLE_OS_PROBER="false")
    e.update(env or {})
    out = subprocess.run(["sh", str(SCRIPT)], env=e, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout


def entries(text):
    return [l for l in text.splitlines() if l.startswith("menuentry ")]


RAYE_ESP = {"EFI/ubuntu/shimx64.efi": "x", "EFI/ubuntu/grubx64.efi": "x",
            "EFI/BOOT/BOOTX64.EFI": "x", "EFI/ubuntu/grub.cfg": "search.fs_uuid b007 root\n"}


def raye_alone():
    return [("/dev/sda", "", "", "", ""),
            ("/dev/sda1", ESP, "vfat", "AAAA-1111", "EFI"),
            ("/dev/sda2", LINUX, "ext4", "b007", "raye_boot"),
            ("/dev/sda3", LINUX, "btrfs", "r007", "raye")]


def test_a_raye_alone_gets_no_entry_and_no_os_prober_run(tmp_path):
    out = run(tmp_path, raye_alone(), {"/dev/sda1": RAYE_ESP})
    assert entries(out) == []
    assert not (tmp_path / "trace").exists()


def test_windows_is_left_to_os_prober(tmp_path):
    esp = dict(RAYE_ESP, **{"EFI/Microsoft/Boot/bootmgfw.efi": "x"})
    out = run(tmp_path, raye_alone(), {"/dev/sda1": esp})
    assert entries(out) == []


def test_fedora_on_btrfs_next_to_raye_is_offered(tmp_path):
    parts = raye_alone() + [("/dev/sda4", ESP, "vfat", "BBBB-2222", ""),
                            ("/dev/sda5", LINUX, "btrfs", "f0f0", "fedora")]
    esps = {"/dev/sda1": RAYE_ESP,
            "/dev/sda4": {"EFI/fedora/shimx64.efi": "x", "EFI/fedora/grubx64.efi": "x"}}
    out = run(tmp_path, parts, esps)
    e = entries(out)
    assert len(e) == 1 and e[0].startswith("menuentry 'Fedora' --class fedora")
    assert "search --no-floppy --fs-uuid --set=root BBBB-2222" in out
    assert "chainloader /EFI/fedora/shimx64.efi" in out
    # the hidden menu opens so the second system can be picked
    assert "set timeout_style=menu" in out


def test_another_raye_on_its_own_efi_partition_is_offered_by_name(tmp_path):
    # install test 5: the new Raye made a second EFI partition (sda4)
    parts = [("/dev/sda1", ESP, "vfat", "AAAA-1111", ""),
             ("/dev/sda2", LINUX, "ext4", "b0a0", "raye_boot"),
             ("/dev/sda3", LINUX, "btrfs", "r0a0", "raye"),
             ("/dev/sda4", ESP, "vfat", "CCCC-3333", ""),
             ("/dev/sda5", LINUX, "ext4", "b007", "raye_boot"),
             ("/dev/sda6", LINUX, "btrfs", "r007", "raye")]
    old = {"EFI/ubuntu/shimx64.efi": "x", "EFI/ubuntu/grub.cfg": "search.fs_uuid b0a0 root\n",
           "EFI/BOOT/BOOTX64.EFI": "x"}
    out = run(tmp_path, parts, {"/dev/sda1": old, "/dev/sda4": RAYE_ESP}, own="/dev/sda4")
    e = entries(out)
    assert len(e) == 1 and "'Raye Linux (sda3)'" not in e[0]
    assert e[0].startswith("menuentry 'Raye Linux (other)' --class raye")
    assert "--set=root AAAA-1111" in out and "chainloader /EFI/ubuntu/shimx64.efi" in out


def test_a_real_ubuntu_is_named_ubuntu(tmp_path):
    parts = raye_alone() + [("/dev/sda4", ESP, "vfat", "DDDD", ""),
                            ("/dev/sda5", LINUX, "ext4", "u0u0", "")]
    esp = {"EFI/ubuntu/shimx64.efi": "x", "EFI/ubuntu/grub.cfg": "search.fs_uuid u0u0 root\n"}
    out = run(tmp_path, parts, {"/dev/sda1": RAYE_ESP, "/dev/sda4": esp})
    assert entries(out)[0].startswith("menuentry 'Ubuntu' --class ubuntu")


def test_a_system_os_prober_finds_is_not_listed_twice(tmp_path):
    parts = raye_alone() + [("/dev/sda4", ESP, "vfat", "DDDD", ""),
                            ("/dev/sda5", LINUX, "ext4", "u0u0", "")]
    esp = {"EFI/debian/shimx64.efi": "x"}
    out = run(tmp_path, parts, {"/dev/sda1": RAYE_ESP, "/dev/sda4": esp},
              prober="/dev/sda5:Debian GNU/Linux 13 (trixie):Debian:linux")
    assert entries(out) == []


def test_only_grub_without_shim_still_gets_an_entry(tmp_path):
    parts = raye_alone() + [("/dev/sda4", ESP, "vfat", "EEEE", "")]
    out = run(tmp_path, parts, {"/dev/sda1": RAYE_ESP, "/dev/sda4": {"EFI/arch/grubx64.efi": "x"}})
    assert "chainloader /EFI/arch/grubx64.efi" in out
    assert entries(out)[0].startswith("menuentry 'Arch Linux'")


def test_nothing_when_os_prober_is_turned_off_or_not_efi(tmp_path):
    parts = raye_alone() + [("/dev/sda4", ESP, "vfat", "BBBB", "")]
    esps = {"/dev/sda1": RAYE_ESP, "/dev/sda4": {"EFI/fedora/shimx64.efi": "x"}}
    assert entries(run(tmp_path, parts, esps, env={"GRUB_DISABLE_OS_PROBER": "true"})) == []
    assert entries(run(tmp_path / "b", parts, esps, efi=False)) == []


def test_a_timeout_set_by_hand_is_kept(tmp_path):
    parts = raye_alone() + [("/dev/sda4", ESP, "vfat", "BBBB", "")]
    esps = {"/dev/sda1": RAYE_ESP, "/dev/sda4": {"EFI/fedora/shimx64.efi": "x"}}
    out = run(tmp_path, parts, esps, env={"GRUB_TIMEOUT": "5"})
    assert entries(out) and "timeout" not in out


def test_the_menu_is_valid_grub(tmp_path):
    check = shutil.which("grub-script-check")
    parts = raye_alone() + [("/dev/sda4", ESP, "vfat", "BBBB", "")]
    esps = {"/dev/sda1": RAYE_ESP, "/dev/sda4": {"EFI/fedora/shimx64.efi": "x", "EFI/opensuse/shim.efi": "x"}}
    out = run(tmp_path, parts, esps)
    assert len(entries(out)) == 2
    if check:
        cfg = tmp_path / "grub.cfg"
        cfg.write_text(out)
        subprocess.run([check, str(cfg)], check=True)


def test_a_folder_with_unusual_signs_is_left_out(tmp_path):
    parts = raye_alone() + [("/dev/sda4", ESP, "vfat", "BBBB", "")]
    esp = {"EFI/fedora/shimx64.efi": "x", "EFI/x'{true;};set raye_test=1;menuentry 'y/shimx64.efi": "x",
           "EFI/a b/shimx64.efi": "x", "EFI/a$b/grubx64.efi": "x"}
    out = run(tmp_path, parts, {"/dev/sda1": RAYE_ESP, "/dev/sda4": esp})
    assert len(entries(out)) == 1 and "fedora" in entries(out)[0]
    assert "raye_test" not in out


def test_a_plugged_in_disk_is_not_read(tmp_path):
    parts = raye_alone() + [("/dev/sdb1", ESP, "vfat", "BBBB", "")]
    esps = {"/dev/sda1": RAYE_ESP, "/dev/sdb1": {"EFI/fedora/shimx64.efi": "x"}}
    assert entries(run(tmp_path / "a", parts, esps, env={"PLUGGED": "/dev/sdb1"})) == []
    # no answer about the disk is a no
    assert entries(run(tmp_path / "b", parts, esps, env={"RAYE_OTHER_CHECK": "/nowhere"})) == []
    assert len(entries(run(tmp_path / "c", parts, esps))) == 1


def test_shipped_after_os_prober():
    lines = [l.split() for l in PATHS.read_text().splitlines() if "32_raye_other_systems" in l]
    assert lines == [["raye-system", "release/grub/32_raye_other_systems", "etc/grub.d/32_raye_other_systems"]]


def run_mounting(tmp, umount_fails=False):
    """The other EFI partition is not mounted yet: the script mounts it
    itself. mount copies the partition's files in, umount takes them away
    and fails when the partition is busy. A second disk with Windows or
    another Linux and its own EFI partition is this case, and it broke
    grub-mkconfig, so the install, at its very last step."""
    bin_ = tmp / "bin"
    disk = tmp / "disk"
    for rel, text in RAYE_ESP.items():
        write(disk / "sda1" / rel, text, 0o644)
    write(disk / "sdb1/EFI/fedora/shimx64.efi", "x", 0o644)
    write(disk / "sdb1/EFI/Microsoft/Boot/bootmgfw.efi", "x", 0o644)
    rows = "\n".join(" ".join(p) for p in raye_alone() + [
        ("/dev/sdb1", ESP, "vfat", "BBBB-2222", "SYSTEM")])
    write(bin_ / "lsblk", "#!/bin/sh\ncat <<'R'\n%s\nR\n" % rows)
    write(bin_ / "findmnt", "#!/bin/sh\ncase \" $* \" in *\" -S \"*) exit 1 ;; esac\necho /dev/sda1\n")
    write(bin_ / "os-prober", "#!/bin/sh\nexit 0\n")
    write(bin_ / "raye-disk-check", "#!/bin/sh\nexit 0\n")
    write(bin_ / "mount", '#!/bin/sh\nfor t; do d=$s; s=$t; done\ncp -r "$DISK/${d##*/}/." "$t/"\n'
                          'echo "$t" > "$t/.mounted"\necho "mount $t" >> "$TRACE"\n')
    write(bin_ / "umount", '#!/bin/sh\necho "umount $1" >> "$TRACE"\n[ -z "$BUSY" ] || exit 32\n'
                           'find "$1" -mindepth 1 -delete\n')
    e = dict(os.environ, PATH="%s:%s" % (bin_, os.environ["PATH"]), DISK=str(disk),
             RAYE_OTHER_EFI=str(tmp), RAYE_OTHER_CHECK="raye-disk-check", TRACE=str(tmp / "trace"), TMPDIR=str(tmp),
             GRUB_TIMEOUT="0", GRUB_DISABLE_OS_PROBER="false", BUSY="1" if umount_fails else "")
    e.pop("RAYE_OTHER_ESPS", None)
    out = subprocess.run(["sh", str(SCRIPT)], env=e, capture_output=True, text=True, timeout=30)
    return out, (tmp / "trace").read_text().split("\n")


def test_an_efi_partition_it_mounts_is_unmounted_and_the_run_succeeds(tmp_path):
    out, trace = run_mounting(tmp_path)
    assert out.returncode == 0, out.stderr
    assert [l.split("'")[1] for l in entries(out.stdout)] == ["Fedora"]
    mounts = [l.split(" ", 1)[1] for l in trace if l.startswith("mount ")]
    assert mounts and all("umount " + m in trace for m in mounts)


def test_a_busy_efi_partition_is_never_emptied_and_never_fails_the_menu(tmp_path):
    out, trace = run_mounting(tmp_path, umount_fails=True)
    assert out.returncode == 0, out.stderr
    left = list(tmp_path.glob("tmp.*/*/EFI/Microsoft/Boot/bootmgfw.efi"))
    assert left, "the files of a partition still mounted were deleted"
