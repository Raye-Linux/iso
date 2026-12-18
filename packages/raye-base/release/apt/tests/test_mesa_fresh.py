# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the opt-in Kisak Mesa Fresh graphics channel and rollback CLI."""
import os
import pathlib
import shutil
import subprocess

import pytest

HERE = pathlib.Path(__file__).resolve().parent
APT = HERE.parent
RELEASE = APT.parent
SRC = APT / "raye-mesa-fresh.sources"
PREF = APT / "raye-mesa-fresh.pref"
KEY = APT / "kisak-mesa-keyring.asc"
CLI = RELEASE / "drivers" / "raye-mesa-fresh"
KISAK_FP = "EB8B81E14DA65431D7504EA8F63F0F2B90935439"


def test_mesa_fresh_source_is_disabled_by_default_and_scoped():
    text = SRC.read_text()
    assert "Enabled: no" in text
    assert "Architectures: amd64 i386" in text
    assert "Suites: resolute" in text
    assert "URIs: https://ppa.launchpadcontent.net/kisak/kisak-mesa/ubuntu" in text
    assert "Signed-By: /usr/share/keyrings/kisak-mesa-keyring.asc" in text


def test_mesa_fresh_pin_limits_ppa_to_graphics_packages():
    text = PREF.read_text()
    assert "Pin: release o=LP-PPA-kisak-kisak-mesa" in text
    assert "Pin-Priority: 100" in text
    assert "Pin-Priority: 550" in text
    assert "mesa-*" in text
    assert "libdrm*" in text


def test_kisak_keyring_fingerprint_matches_launchpad():
    if not shutil.which("gpg"):
        pytest.skip("gpg is not installed here")
    proc = subprocess.run(
        ["gpg", "--show-keys", "--with-colons", str(KEY)],
        capture_output=True,
        text=True,
        check=True,
    )
    fps = [
        line.split(":")[9]
        for line in proc.stdout.splitlines()
        if line.startswith("fpr:")
    ]
    assert KISAK_FP in fps


def test_cli_toggles_channel_and_rolls_back_kisak_packages(tmp_path):
    assert os.access(CLI, os.X_OK)
    root = tmp_path / "root"
    src_copy = root / "etc/apt/sources.list.d/raye-mesa-fresh.sources"
    src_copy.parent.mkdir(parents=True)
    src_copy.write_text(SRC.read_text())

    log = tmp_path / "log"
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_apt = fake_bin / "apt-get"
    fake_apt.write_text(
        f'#!/bin/sh\necho "apt-get $*" >> "{log}"\n'
        f'if [ -f "{root}/etc/apt/preferences.d/99raye-mesa-rollback.pref" ]; then\n'
        f'  echo "rollback-pin-present" >> "{log}"\n'
        f'fi\n'
    )
    fake_apt.chmod(0o755)
    fake_dpkg = fake_bin / "dpkg-query"
    fake_dpkg.write_text(
        '#!/bin/sh\n'
        'if [ "$3" = "mesa-vulkan-drivers" ]; then\n'
        '  echo "26.3.2~kisak1~r (amd64)"\n'
        'else\n'
        '  printf "ii \\tmesa-vulkan-drivers:amd64\\t26.3.2~kisak1~r\\n"\n'
        '  printf "ii \\tlibgl1-mesa-dri:i386\\t26.3.2~kisak1~r\\n"\n'
        '  printf "ii \\tlibc6:amd64\\t2.43-2ubuntu2.8\\n"\n'
        'fi\n'
    )
    fake_dpkg.chmod(0o755)

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "RAYE_MESA_ROOT": str(root),
        "RAYE_APT_GET": str(fake_apt),
        "RAYE_DPKG_QUERY": str(fake_dpkg),
    }

    # Default status is disabled
    proc = subprocess.run([str(CLI), "status"], env=env, capture_output=True, text=True)
    assert proc.returncode == 0
    assert "channel: disabled" in proc.stdout

    # Enable flips Enabled: yes and runs apt-get update + upgrade
    proc = subprocess.run([str(CLI), "enable"], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "Enabled: yes" in src_copy.read_text()
    lines = log.read_text().splitlines()
    assert "apt-get update" in lines
    assert "apt-get upgrade -y" in lines

    # Disable flips Enabled: no, applies temporary rollback pin for ~kisak pkgs, and cleans up pin
    log.write_text("")
    proc = subprocess.run([str(CLI), "disable"], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "Enabled: no" in src_copy.read_text()
    lines = log.read_text().splitlines()
    assert "apt-get update" in lines
    assert "rollback-pin-present" in lines
    assert any(
        l.startswith("apt-get install -y --allow-downgrades")
        and "mesa-vulkan-drivers:amd64" in l
        and "libgl1-mesa-dri:i386" in l
        and "libc6" not in l
        for l in lines
    ), lines
    assert not (root / "etc/apt/preferences.d/99raye-mesa-rollback.pref").exists()
