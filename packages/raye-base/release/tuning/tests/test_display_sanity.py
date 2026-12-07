import json
import os
from pathlib import Path
import subprocess

import pytest


RELEASE = Path(__file__).resolve().parents[2]


def mode(mode_id, width, height, refresh=60, **flags):
    return dict(id=mode_id, size=dict(width=width, height=height),
                refreshRate=refresh, **flags)


@pytest.fixture
def login(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    doctor = bin_dir / "kscreen-doctor"
    doctor.write_text("""#!/bin/sh
if [ "$1" = --json ]; then
    cat "$HOME/outputs"
else
    printf '%s\n' "$@" >> "$HOME/calls"
fi
""")
    doctor.chmod(0o755)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")

    def run(*outputs, raw=None):
        (tmp_path / "outputs").write_text(
            json.dumps({"outputs": outputs}) if raw is None else raw
        )
        calls = tmp_path / "calls"
        calls.unlink(missing_ok=True)
        autostart = RELEASE / "xdg/autostart/raye-display-sanity.desktop"
        if autostart.exists():
            assert "Exec=/usr/libexec/raye-display-sanity" in autostart.read_text().splitlines()
            subprocess.run([RELEASE / "tuning/raye-display-sanity"], check=True)
        return calls.read_text().splitlines() if calls.exists() else []

    return run


def output(*modes, scale=1, **properties):
    return dict(name="HDMI-A-1", enabled=True, currentModeId=modes[0]["id"],
                modes=modes, scale=scale) | properties


def test_larger_mode(login):
    screen = output(mode("low", 1024, 768), mode("full", 1920, 1080))
    assert login(screen) == ["output.HDMI-A-1.mode.full"]
    assert login(screen) == []
    assert login(screen | {"scale": 2}) == []


@pytest.mark.parametrize("width,height,scale,expected", [
    (1920, 1080, 2, ["output.HDMI-A-1.scale.1.5"]),
    (3840, 2160, 2, []),
    (1920, 1080, 1.25, []),
    (1024, 768, 2, ["output.HDMI-A-1.scale.1"]),
])
def test_scale(login, width, height, scale, expected):
    assert login(output(mode("current", width, height), scale=scale)) == expected


def test_preferred_mode_then_scale(login):
    screen = output(mode("low", 1024, 768), mode("fast", 1920, 1080, 60),
                    mode("preferred", 1920, 1080, 50), scale=2,
                    preferredModes=["preferred"])
    assert login(screen) == ["output.HDMI-A-1.mode.preferred", "output.HDMI-A-1.scale.1.5"]


def test_refresh_family(login):
    screen = output(mode("low", 1024, 768, 59.94), mode("fast", 1920, 1080, 120),
                    mode("full", 1920, 1080, 60), mode("slower", 1920, 1080, 50))
    assert login(screen) == ["output.HDMI-A-1.mode.full"]


def test_disabled_and_replaced_display(login):
    screen = output(mode("full", 1920, 1080), scale=2, edid={"serial": "A"})
    assert login(screen | {"enabled": False}) == []
    assert login(screen) == ["output.HDMI-A-1.scale.1.5"]
    assert login(screen) == []
    assert login(screen | {"edid": {"serial": "B"}}) == ["output.HDMI-A-1.scale.1.5"]


@pytest.mark.parametrize("raw", ["invalid", "{}", "null", '{"outputs":[null]}'])
def test_invalid_json(login, raw):
    assert login(raw=raw) == []


def test_no_mode_in_refresh_family(login):
    screen = output(mode("low", 1024, 768), mode("fast", 1920, 1080, 120))
    assert login(screen) == []


def test_missing_doctor(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path))
    result = subprocess.run([RELEASE / "tuning/raye-display-sanity"],
                            check=True, capture_output=True)
    assert result.stdout == result.stderr == b""
    assert not (tmp_path / ".local/state/raye/display-seen").exists()


def test_autostart_is_hidden_from_startup_apps():
    lines = (RELEASE / "xdg/autostart/raye-display-sanity.desktop").read_text().splitlines()
    assert "NoDisplay=true" in lines
    assert "Hidden=true" not in lines


def test_never_switches_144hz_preferred_1080p_to_fake_4k_60hz(login):
    # BenQ EX2510 / HDMI 2.0 gaming monitors expose a non-preferred 4K@59.94Hz
    # console downscale mode alongside their native 1080p@144Hz preferred mode.
    screen = output(
        mode("native144", 1920, 1080, 144, preferred=True),
        mode("native60", 1920, 1080, 60),
        mode("fake4k", 3840, 2160, 59.94),
    )
    assert login(screen) == []


def test_heals_monitor_stuck_on_fake_4k_back_to_native_144hz(login):
    screen = output(
        mode("fake4k", 3840, 2160, 59.94),
        mode("native144", 1920, 1080, 144),
        mode("native60", 1920, 1080, 60, preferred=True),
    )
    assert login(screen) == ["output.HDMI-A-1.mode.native144"]


def test_never_downgrades_high_refresh_without_preferred_flag(login):
    screen = output(
        mode("fast", 1920, 1080, 144),
        mode("fake4k", 3840, 2160, 59.94),
    )
    assert login(screen) == []

