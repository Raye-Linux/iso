# SPDX-License-Identifier: GPL-3.0-or-later
"""What nobody needs yet starts after the sign-in screen."""
import pathlib
import re

BOOT = pathlib.Path(__file__).resolve().parent.parent
PATHS = (BOOT.parent.parent / "debian" / "raye-release-paths").read_text()


def test_what_nobody_needs_yet_starts_after_the_sign_in_screen():
    units = sorted(p.stem for p in (BOOT / "after-sign-in-screen").iterdir())
    assert units == ["accounts-daemon", "e2scrub_reap", "udisks2"]
    for unit in units:
        conf = (BOOT / "after-sign-in-screen" / f"{unit}.conf").read_text()
        # an order and nothing else: who asks for one of them still gets it
        assert [l for l in conf.splitlines() if l and l[0] != "#"] == ["[Unit]", "After=display-manager.service"]
        assert f"release/boot/after-sign-in-screen/{unit}.conf  usr/lib/systemd/system/{unit}.service.d/" in PATHS
    # a unit the sign-in screen waits for must never be among them: the
    # start would wait for itself
    for unit in BOOT.parent.rglob("*.service"):
        text = unit.read_text()
        if re.search(r"^Before=.*display-manager", text, re.M):
            assert not any(u in text for u in units), unit
