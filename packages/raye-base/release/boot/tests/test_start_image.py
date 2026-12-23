# SPDX-License-Identifier: GPL-3.0-or-later
"""The start image does not wait where nothing needs it to."""
import os
import pathlib
import re
import subprocess

import pytest

BOOT = pathlib.Path(__file__).resolve().parent.parent
PATHS = (BOOT.parent.parent / "debian" / "raye-release-paths").read_text()
# the end of plymouth's own init-premount script
SPLASH = """if [ "${SPLASH}" = "true" ]
then
\tmkdir -m 0755 /run/plymouth
\t/usr/sbin/plymouthd --mode=boot --attach-to-session --pid-file=/run/plymouth/pid
\t/usr/bin/plymouth --show-splash
fi
"""


def hook(dest):
    subprocess.run(["sh", str(BOOT / "raye-start-picture")], check=True, env={"PATH": os.environ["PATH"], "DESTDIR": str(dest)})


def test_the_start_goes_on_while_the_screen_is_drawn(tmp_path):
    script = tmp_path / "scripts/init-premount/plymouth"
    script.parent.mkdir(parents=True)
    script.write_text(SPLASH)
    hook(tmp_path)
    hook(tmp_path)
    assert script.read_text() == SPLASH.replace("--show-splash\n", "--show-splash &\n")


def test_no_screen_in_the_initramfs(tmp_path):
    hook(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("cmdline, loaded", [
    ("root=UUID=1 ro rootflags=subvol=@ quiet splash", ["-qb btrfs"]),
    ("root=UUID=1 ro rootflags=noatime,subvol=@", ["-qb btrfs"]),
    ("root=UUID=1 ro quiet splash", []),
    ("boot=casper quiet splash", []),
])
def test_btrfs_only_when_the_system_is_on_it(tmp_path, cmdline, loaded):
    line, log, tool = tmp_path / "cmdline", tmp_path / "log", tmp_path / "modprobe"
    line.write_text(cmdline + "\n")
    log.write_text("")
    tool.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n')
    tool.chmod(0o755)
    # the pipe closes when the background modprobe is done too
    subprocess.run(["sh", str(BOOT / "raye-preload")], check=True, capture_output=True,
                   env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "RAYE_CMDLINE": str(line)})
    assert log.read_text().splitlines() == loaded


@pytest.mark.parametrize("name, dest", [("raye-start-picture", "hooks"), ("raye-preload", "scripts/init-top")])
def test_it_reaches_the_installed_system(name, dest):
    assert re.search(rf"(?m)^raye-system +release/boot/{name} +usr/share/initramfs-tools/{dest}/{name}$", PATHS)
