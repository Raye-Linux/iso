# SPDX-License-Identifier: GPL-3.0-or-later
"""Mounting the disks is not held back."""
import pathlib
import re

BOOT = pathlib.Path(__file__).resolve().parent.parent
PATHS = (BOOT.parent.parent / "debian" / "raye-release-paths").read_text()


def test_mounts_do_not_wait_for_the_next_second():
    assert "ManagerEnvironment=SYSTEMD_DEFAULT_MOUNT_RATE_LIMIT_BURST=50" in (BOOT / "raye-mounts.conf").read_text().splitlines()


def test_it_reaches_the_installed_system():
    assert re.search(r"(?m)^raye-system +release/boot/raye\-mounts\.conf +usr/lib/systemd/system\.conf\.d/50\-raye\-mounts\.conf$", PATHS)
