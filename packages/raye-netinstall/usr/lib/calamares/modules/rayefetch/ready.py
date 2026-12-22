# SPDX-License-Identifier: GPL-3.0-or-later
"""Can the new system start? Setup lets some of its own steps fail (their "-"),
so what they and the boot loader had to leave on the disk is looked at here."""
import glob
import os
import re

EFI = ("EFI/ubuntu/shimx64.efi", "EFI/ubuntu/grubx64.efi", "EFI/BOOT/BOOTX64.EFI")
SMALLEST = {"vmlinuz": 1_000_000, "initrd.img": 1_000_000}


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _there(top, name):
    """A FAT disk doesn't care about capitals, a test folder does."""
    for part in name.split("/"):
        try:
            found = [entry for entry in os.listdir(top) if entry.lower() == part.lower()]
        except OSError:
            return False
        if not found:
            return False
        top = os.path.join(top, found[0])
    return _size(top) > 0


def lacks(root, efi):
    """What the start of the new system would miss, in words for the log."""
    boot, wrong, kernels = os.path.join(root, "boot"), [], []
    for path in glob.glob(os.path.join(boot, "vmlinuz-*")):
        version = os.path.basename(path)[len("vmlinuz-"):]
        if _size(path) >= SMALLEST["vmlinuz"] and _size(os.path.join(boot, "initrd.img-" + version)) >= SMALLEST["initrd.img"]:
            kernels.append(version)
    if not kernels:
        wrong.append("no kernel with its start file in /boot")
    try:
        with open(os.path.join(boot, "grub/grub.cfg"), encoding="utf-8", errors="replace") as f:
            named = re.findall(r"^\s*linux\s+\S*vmlinuz-(\S+)", f.read(), re.M)
    except OSError:
        named = []
    if not set(named) & set(kernels):
        wrong.append("the start menu names no kernel of this disk")
    if efi:
        # Secure Boot refuses Raye's own kernel until its key is confirmed
        if not any(version.endswith("-generic") for version in set(named) & set(kernels)):
            wrong.append("no Ubuntu kernel to start with before the Raye key is confirmed")
        wrong += [f"missing on the EFI partition: {name}" for name in EFI if not _there(os.path.join(boot, "efi"), name)]
    elif not _size(os.path.join(boot, "grub/i386-pc/core.img")):
        wrong.append("the boot loader for BIOS is not installed")
    return wrong
