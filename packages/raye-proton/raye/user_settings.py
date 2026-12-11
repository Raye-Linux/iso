# SPDX-License-Identifier: GPL-3.0-or-later
"""Raye Proton's settings: Direct3D on OpenGL where this GPU cannot run DXVK.

Proton reads user_settings from this file before each game; a key the
game's launch options already set (PROTON_USE_WINED3D=0 %command%) wins.

DXVK 3.1 skips GPUs that lack a feature it requires (an Intel HD Graphics
5500 has no descriptor indexing): with no GPU left the game does not start.
raye-wine-gpu (Raye WinLayer) knows which GPUs those are. Proton runs
inside Steam's runtime, where /opt/raye-wine is out of reach, so this reads
the answer raye-wine-gpu kept in ~/.cache/raye/winlayer-gpu (the home is
shared with the runtime; raye-proton-setup asks it at every sign-in) and
asks raye-wine-gpu itself when it can be reached. direct3d=vulkan or
opengl in ~/.config/raye/windows.conf, or RAYE_WINDOWS_DIRECT3D, wins.
"""
import os
import subprocess

PROBES = ("/opt/raye-wine/bin/raye-wine-gpu", "/run/host/opt/raye-wine/bin/raye-wine-gpu")
CACHE_HEADER = "raye-winlayer-gpu "


def _home(var, default):
    value = os.environ.get(var, "")
    return value if value.startswith("/") else os.path.join(os.path.expanduser("~"), default)


def _choice():
    """vulkan, opengl or "" from the environment or windows.conf."""
    word = os.environ.get("RAYE_WINDOWS_DIRECT3D", "")
    if word in ("vulkan", "opengl"):
        return word
    word = ""
    try:
        with open(os.path.join(_home("XDG_CONFIG_HOME", ".config"), "raye", "windows.conf")) as f:
            for line in f:
                key, eq, value = line.strip().partition("=")
                if eq and key.strip() == "direct3d" and value.strip() in ("vulkan", "opengl", "auto"):
                    word = value.strip()
    except OSError:
        pass
    return "" if word == "auto" else word


def _asked():
    """True or False from raye-wine-gpu --proton, None when out of reach."""
    for probe in PROBES:
        if not os.access(probe, os.X_OK):
            continue
        try:
            done = subprocess.run([probe, "--proton"], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            continue
        if done.returncode in (0, 1):
            return "PROTON_USE_WINED3D=1" in done.stdout.split()
    return None


def _kept():
    """True when the kept answer says DXVK cannot run here."""
    try:
        with open(os.path.join(_home("XDG_CACHE_HOME", ".cache"), "raye", "winlayer-gpu")) as f:
            lines = f.read().splitlines()
    except OSError:
        return False
    return len(lines) > 1 and lines[0].startswith(CACHE_HEADER) and lines[1].split()[:1] == ["0"]


def opengl():
    choice = _choice()
    if choice:
        return choice == "opengl"
    asked = _asked()
    return _kept() if asked is None else asked


user_settings = {"PROTON_USE_WINED3D": "1"} if opengl() else {}
