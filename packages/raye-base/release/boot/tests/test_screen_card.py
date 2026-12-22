# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-screen-card: the initramfs does not sleep once a screen is there."""
import os
import pathlib
import subprocess

import pytest

HOOK = pathlib.Path(__file__).resolve().parent.parent / "raye-screen-card"

# the checks of initramfs-tools 0.151's init-top/framebuffer, as it writes them
CHECK = """\tif    ! [ -d /sys/class/graphics/fbcon ] \\
\t   || ! [ -d /sys/class/graphics/fb0   ] \\
\t   || ! [ -d /sys/class/drm/card0      ]
\tthen
\t\t%s
\tfi
"""
SCRIPT = "#!/bin/sh\n" + CHECK % "udevadm settle" + CHECK % "sleep 1" + CHECK % "modprobe -q vesafb"


def start(tmp_path, screens, script=SCRIPT, hook=True):
    """What the script runs with these /sys/class entries."""
    dest = tmp_path / "initramfs"
    target = dest / "scripts/init-top/framebuffer"
    target.parent.mkdir(parents=True)
    target.write_text(script)
    target.chmod(0o755)
    if hook:
        subprocess.run(["sh", str(HOOK)], check=True, env={"PATH": os.environ["PATH"], "DESTDIR": str(dest)})
    sysdir = tmp_path / "sys"
    (sysdir / "class/drm").mkdir(parents=True)
    for s in screens:
        (sysdir / "class" / s).mkdir(parents=True)
    log = tmp_path / "log"
    log.write_text("")
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("udevadm", "sleep", "modprobe"):
        (tools / name).write_text(f'#!/bin/sh\necho {name} >> "{log}"\n')
        (tools / name).chmod(0o755)
    text = target.read_text().replace("/sys/", f"{sysdir}/")
    subprocess.run(["sh", "-c", text], check=True, env={"PATH": f"{tools}:{os.environ['PATH']}"})
    assert os.access(target, os.X_OK)
    return log.read_text().split()


CONSOLE = ["graphics/fbcon", "graphics/fb0"]


def test_stock_script_sleeps_when_the_real_driver_is_card1(tmp_path):
    assert "sleep" in start(tmp_path, CONSOLE + ["drm/card1"], hook=False)


@pytest.mark.parametrize("card", ["card0", "card1", "card2"])
def test_any_card_is_a_screen(tmp_path, card):
    assert start(tmp_path, CONSOLE + [f"drm/{card}", f"drm/{card}-HDMI-A-1"]) == []


@pytest.mark.parametrize("screens", [[], CONSOLE, ["drm/card1"], CONSOLE + ["drm/renderD128"]])
def test_without_a_screen_it_still_waits(tmp_path, screens):
    assert start(tmp_path, screens) == ["udevadm", "sleep", "modprobe"]


def test_another_script_is_left_alone(tmp_path):
    other = "#!/bin/sh\nudevadm settle\n"
    assert start(tmp_path, [], script=other) == ["udevadm"]
    assert (tmp_path / "initramfs/scripts/init-top/framebuffer").read_text() == other


def test_no_script_is_no_error(tmp_path):
    subprocess.run(["sh", str(HOOK)], check=True, env={"PATH": os.environ["PATH"], "DESTDIR": str(tmp_path)})
