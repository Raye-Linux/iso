# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-stretch: a game played at a low resolution (CS2 at 1280 x 960,
stretched) runs inside gamescope, which scales it to the screen with the
filter chosen (smooth, sharp pixels or FSR) and scales the mouse pointer
with it. Without a choice, or without gamescope, the game starts as it is."""
import os
import pathlib
import subprocess

import pytest

TOOL = pathlib.Path(__file__).resolve().parent.parent / "raye-stretch"


def fake(path, name):
    p = path / name
    p.write_text('#!/bin/sh\necho "%s $*"\n' % name)
    p.chmod(0o755)
    return p


@pytest.fixture
def home(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gamescope = fake(bin_dir, "gamescope")
    game = fake(bin_dir, "game")
    drm = tmp_path / "drm"
    for name, status, modes in (("card1-HDMI-A-1", "disconnected", ""),
                                ("card1-DP-1", "connected", "2560x1440\n1920x1080\n")):
        d = drm / name
        d.mkdir(parents=True)
        (d / "status").write_text(status + "\n")
        (d / "modes").write_text(modes)
    conf = tmp_path / "stretch.conf"

    def run(*args, text=None, env_extra=None, gs=True):
        if text is not None:
            conf.write_text(text)
        env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path),
               "RAYE_STRETCH_CONF": str(conf), "RAYE_STRETCH_DRM": str(drm),
               "RAYE_STRETCH_GAMESCOPE": str(gamescope) if gs else str(tmp_path / "none")}
        env.update(env_extra or {})
        r = subprocess.run(["sh", str(TOOL), *args], env=env, capture_output=True, text=True, timeout=10)
        return r

    run.game = str(game)
    return run


def test_no_choice_starts_the_game_as_it_is(home):
    r = home(home.game, "-novid")
    assert r.returncode == 0
    assert r.stdout.strip() == "game -novid"


def test_smooth_stretch_to_the_screen(home):
    r = home(home.game, "-novid", text="size=1280x960\nscaling=stretch\nfilter=smooth\noutput=2560x1440\n")
    assert r.stdout.strip() == ("gamescope -w 1280 -h 960 -W 2560 -H 1440 -S stretch -F linear -f -- "
                                + home.game + " -novid")


@pytest.mark.parametrize("choice,flag", [("sharp", "nearest"), ("fsr", "fsr"), ("smooth", "linear")])
def test_filters(home, choice, flag):
    r = home(home.game, text="size=1280x960\nfilter=%s\noutput=1920x1080\n" % choice)
    assert " -F %s " % flag in r.stdout


def test_black_bars_keep_the_shape(home):
    r = home(home.game, text="size=1280x960\nscaling=fit\noutput=1920x1080\n")
    assert " -S fit " in r.stdout


def test_screen_size_from_the_connected_screen(home):
    r = home(home.game, text="size=1024x768\n")
    assert " -W 2560 -H 1440 " in r.stdout


def test_size_given_in_the_launch_option_wins(home):
    r = home("1440x1080", home.game, text="size=1280x960\noutput=1920x1080\n")
    assert r.stdout.startswith("gamescope -w 1440 -h 1080 ")
    assert r.stdout.strip().endswith("-- " + home.game)


def test_size_in_the_launch_option_alone_is_enough(home):
    r = home("1280x960", home.game)
    assert r.stdout.startswith("gamescope -w 1280 -h 960 -W 2560 -H 1440 -S stretch -F linear -f -- ")


@pytest.mark.parametrize("text", ["size=abc\n", "size=0x0\n", "size=99999x10\n", "size=1280x960;rm\n"])
def test_bad_size_starts_the_game_as_it_is(home, text):
    r = home(home.game, text=text)
    assert r.stdout.strip() == "game"


def test_without_gamescope_the_game_still_starts(home):
    r = home(home.game, text="size=1280x960\n", gs=False)
    assert r.returncode == 0
    assert r.stdout.strip() == "game"
    assert "gamescope" in r.stderr


def test_never_inside_gamescope_twice(home):
    r = home(home.game, text="size=1280x960\n", env_extra={"GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0"})
    assert r.stdout.strip() == "game"


def test_turned_off(home):
    r = home(home.game, text="enabled=false\nsize=1280x960\n")
    assert r.stdout.strip() == "game"


def test_nothing_to_start(home):
    r = home()
    assert r.returncode == 2
    assert "raye-stretch %command%" in r.stderr
