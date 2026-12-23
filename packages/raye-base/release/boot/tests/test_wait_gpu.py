# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-wait-gpu: the sign-in screen waits for the graphics drivers.

An AMD laptop (2026-11-28) got a black sign-in screen and a black desktop:
SDDM started on the start-up framebuffer while amdgpu was still setting the
card up. The helper waits until each display card the system can drive has
its DRM card, never longer than the limit, and never fails SDDM.
"""
import os
import pathlib
import subprocess
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
HELPER = HERE.parent / "raye-wait-gpu"
DROPIN = HERE.parent / "sddm.service.d" / "raye-wait-gpu.conf"


def card(sys, slot, cls="0x030000", alias="pci:v00001002d00001681", drm=False):
    dev = sys / "bus" / "pci" / "devices" / slot
    dev.mkdir(parents=True)
    (dev / "class").write_text(cls + "\n")
    (dev / "modalias").write_text(alias + "\n")
    if drm:
        (dev / "drm" / "card1").mkdir(parents=True)
    return dev


def fake_modprobe(tmp_path, known=("pci:v00001002",)):
    path = tmp_path / "modprobe"
    cases = " ".join(f'{k}*) echo amdgpu ;;' for k in known)
    path.write_text(f'#!/bin/sh\n[ "$1" = -R ] || exit 1\ncase "$2" in {cases} esac\n')
    path.chmod(0o755)
    return path


def run(sys, modprobe, limit="2"):
    env = dict(os.environ, RAYE_SYSFS=str(sys), RAYE_MODPROBE=str(modprobe),
               RAYE_WAIT_GPU_SECONDS=limit, RAYE_WAIT_GPU_STEP="0.05")
    start = time.monotonic()
    done = subprocess.run([str(HELPER)], env=env, capture_output=True, text=True)
    return done, time.monotonic() - start


def test_ready_cards_start_at_once(tmp_path):
    sys = tmp_path / "sys"
    card(sys, "0000:03:00.0", drm=True)
    card(sys, "0000:00:1f.3", cls="0x040300")  # audio: not a display card
    done, took = run(sys, fake_modprobe(tmp_path))
    assert done.returncode == 0 and took < 1 and not done.stderr


def test_waits_until_the_driver_gives_the_card(tmp_path):
    sys = tmp_path / "sys"
    dev = card(sys, "0000:03:00.0")
    def amdgpu_late():
        time.sleep(0.6)
        (dev / "drm" / "card1").mkdir(parents=True)
    t = threading.Thread(target=amdgpu_late)
    t.start()
    done, took = run(sys, fake_modprobe(tmp_path), limit="5")
    t.join()
    assert done.returncode == 0 and 0.5 < took < 3, took
    assert not done.stderr


def test_gives_up_after_the_limit_and_still_lets_sddm_start(tmp_path):
    sys = tmp_path / "sys"
    card(sys, "0000:03:00.0")  # probe failed: never a card
    done, took = run(sys, fake_modprobe(tmp_path), limit="1")
    assert done.returncode == 0 and 0.9 < took < 2.5, took
    assert "0000:03:00.0" in done.stderr


def test_a_card_no_driver_knows_is_not_waited_for(tmp_path):
    sys = tmp_path / "sys"
    card(sys, "0000:01:00.0", alias="pci:v000010DEd00001C03")  # no module here
    card(sys, "0000:00:02.0", alias="pci:v00008086d00005916", drm=True)
    done, took = run(sys, fake_modprobe(tmp_path), limit="3")
    assert done.returncode == 0 and took < 1


def test_no_sysfs_no_wait(tmp_path):
    done, took = run(tmp_path / "missing", fake_modprobe(tmp_path))
    assert done.returncode == 0 and took < 1


def test_the_dropin_never_blocks_sddm():
    lines = [l.strip() for l in DROPIN.read_text().splitlines()]
    assert "[Service]" in lines
    assert "ExecStartPre=-/usr/libexec/raye-wait-gpu" in lines


def test_simpledrm_alone_does_not_count_as_the_card(tmp_path):
    # the start-up framebuffer has a DRM card of its own, outside the PCI
    # device: SDDM must still wait for the real driver of the display card
    sys = tmp_path / "sys"
    card(sys, "0000:01:00.0", cls="0x030200", alias="pci:v000010DEd00002560")
    (sys / "class" / "drm" / "card0").mkdir(parents=True)
    (sys / "devices" / "platform" / "simple-framebuffer.0" / "drm" / "card0").mkdir(parents=True)
    done, took = run(sys, fake_modprobe(tmp_path, known=("pci:v000010DE",)), limit="0.5")
    assert took >= 0.45, took
    assert "0000:01:00.0" in done.stderr


def test_waits_15_seconds_at_most_by_default():
    text = HELPER.read_text()
    assert "limit=${RAYE_WAIT_GPU_SECONDS:-15}" in text


def test_no_program_is_started_when_every_card_is_ready(tmp_path):
    # some 30 devices on a PC, a program for each was 0.15 s of every start
    pci = tmp_path / "sys/bus/pci/devices"
    for n in range(30):
        (pci / f"0000:00:{n:02x}.0").mkdir(parents=True)
        (pci / f"0000:00:{n:02x}.0" / "class").write_text("0x060400\n")
    card = pci / "0000:01:00.0"
    (card / "drm/card1").mkdir(parents=True)
    (card / "class").write_text("0x030000\n")
    (tmp_path / "bin").mkdir()
    r = subprocess.run(["/bin/sh", str(HELPER)], env={"PATH": str(tmp_path / "bin"), "RAYE_SYSFS": str(tmp_path / "sys")},
                       capture_output=True, text=True)
    assert (r.returncode, r.stderr) == (0, "")
