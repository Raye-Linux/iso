#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""firmware.py MODULES FIRMWARE OUT: copies the firmware the network drivers
in MODULES (.../modules/<version>) can load, and nothing else."""
import fnmatch
import os
import pathlib
import re
import shutil
import subprocess
import sys

# read by the drivers without being declared in them
SILENT = re.compile(r"(ath|brcm|cypress|qca|intel/iwlwifi|iwlwifi|regulatory\.db)")
SILENT_FILES = re.compile(r"(board(-2)?\.bin|\.pnvm|regulatory\.db.*|\.clm_blob|brcmfmac.*\.txt|firmware-\d+\.bin|/m3\.bin|/amss\.bin)$")
# big, and only in access points or servers
NOT_IN_PCS = re.compile(r"(ath12k/QCN|ath11k/(IPQ|QCN)|mediatek/mt7996|mediatek/mt798|liquidio|cxgb|bnx2x|mellanox|netronome|qed|prestera)")
NUMBERED = re.compile(r"(.*-)c?(\d+)(\.ucode)$")


def wanted(modules):
    files = [str(p) for p in pathlib.Path(modules, "kernel/drivers/net").rglob("*.ko*")]
    names = set()
    for at in range(0, len(files), 200):
        names |= set(subprocess.run(["modinfo", "-F", "firmware", *files[at:at + 200]], capture_output=True, text=True,
                                    check=True).stdout.split())
    return names


def picked(names, have):
    keep = {name for name in have if SILENT.match(name) and SILENT_FILES.search(name)}
    families = {}
    for name in have:
        found = NUMBERED.match(name)
        if found and "iwlwifi" in name:
            families.setdefault(found[1], []).append((int(found[2]), name))
    for want in names:
        if any(c in want for c in "*?["):
            keep |= {name for name in have if fnmatch.fnmatch(name, want)}
        elif want in have:
            keep.add(want)
    # one of each Intel family is enough, but which one the driver takes
    # depends on its version: the two newest
    keep = {name for name in keep if "iwlwifi" not in name or not NUMBERED.match(name)}
    for family in families.values():
        keep |= {name for _, name in sorted(family)[-2:]}
    return {name for name in keep if not NOT_IN_PCS.search(name)}


def main(modules, firmware, out):
    base = pathlib.Path(firmware)
    have = {re.sub(r"\.(zst|xz)$", "", str(p.relative_to(base))): p for p in base.rglob("*") if p.is_file()}
    keep = picked(wanted(modules), have)
    for name in sorted(keep):
        real = have[name]
        to = pathlib.Path(out, real.relative_to(base))
        to.parent.mkdir(parents=True, exist_ok=True)
        if real.is_symlink():
            goal = pathlib.Path(os.path.realpath(real))
            if goal.is_relative_to(base.resolve()):
                aim = pathlib.Path(out, goal.relative_to(base.resolve()))
                aim.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(goal, aim)
            to.symlink_to(os.readlink(real)) if not to.is_symlink() else None
        elif not to.exists():
            shutil.copy2(real, to)
    print(f"{len(keep)} firmware files")


if __name__ == "__main__":
    main(*sys.argv[1:4])
