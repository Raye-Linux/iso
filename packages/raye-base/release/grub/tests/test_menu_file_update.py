# SPDX-License-Identifier: GPL-3.0-or-later
"""Older installs get the new start menu file; one a person changed stays."""
import hashlib
import os
import pathlib
import re
import subprocess

import pytest

TOP = pathlib.Path(__file__).resolve().parents[3]
NEW = TOP / "release/grub/32_raye_other_systems"
POSTINST = TOP / "debian/raye-system.postinst"
FILE = "etc/grub.d/32_raye_other_systems"
COPY = "usr/share/raye-system/32_raye_other_systems"
BLOCK = re.compile(r"^    # start menu file: begin$.*?^    # start menu file: end$", re.M | re.S)
SHIPPED = {"0d3b7f33e5471eeffdf835922a2fbb9f", "7dd3f8d0dd2a26eccc495b9db7af37e3"}


@pytest.fixture
def pc(tmp_path):
    """An install whose start menu file has the checksum the script asks for."""
    for name in (FILE, COPY):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / COPY).write_bytes(NEW.read_bytes())
    old = tmp_path / FILE
    old.write_text("#!/bin/sh\necho old\n")
    old.chmod(0o755)
    return tmp_path


def configure(root, known=None):
    block = BLOCK.search(POSTINST.read_text())
    assert block, "the install script has no part for the start menu file"
    text = block[0]
    if known:       # the old file itself is not in the tree any more: its stand-in's checksum takes its place
        text = text.replace(sorted(SHIPPED)[1], known)
    return subprocess.run(["sh", "-ec", text], env={**os.environ, "DPKG_ROOT": str(root)}, capture_output=True, text=True)


def md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest()


def test_an_old_file_of_raye_is_replaced(pc):
    (pc / (FILE + ".dpkg-dist")).write_bytes(NEW.read_bytes())
    r = configure(pc, md5(pc / FILE))
    assert r.returncode == 0, r.stderr
    assert (pc / FILE).read_bytes() == NEW.read_bytes()
    assert (pc / FILE).stat().st_mode & 0o777 == 0o755
    assert os.listdir(pc / "etc/grub.d") == ["32_raye_other_systems"]


def test_a_changed_file_stays(pc):
    dist = pc / (FILE + ".dpkg-dist")
    dist.write_text("new")
    before = (pc / FILE).read_bytes()
    assert configure(pc).returncode == 0
    assert (pc / FILE).read_bytes() == before
    assert dist.exists()


def test_a_file_that_was_turned_off_stays_off(pc):
    (pc / FILE).chmod(0o644)
    assert configure(pc, md5(pc / FILE)).returncode == 0
    assert (pc / FILE).read_bytes() == NEW.read_bytes()
    assert (pc / FILE).stat().st_mode & 0o777 == 0o644


def test_a_deleted_file_stays_deleted(pc):
    (pc / FILE).unlink()
    assert configure(pc).returncode == 0
    assert os.listdir(pc / "etc/grub.d") == []


def test_a_link_stays(pc):
    own = pc / "own"
    own.write_bytes((pc / FILE).read_bytes())
    (pc / FILE).unlink()
    (pc / FILE).symlink_to(own)
    assert configure(pc, md5(own)).returncode == 0
    assert (pc / FILE).is_symlink()


def test_a_missing_copy_changes_nothing_and_does_not_stop_the_install(pc):
    (pc / COPY).unlink()
    before = (pc / FILE).read_bytes()
    assert configure(pc, md5(pc / FILE)).returncode == 0
    assert (pc / FILE).read_bytes() == before


def test_a_second_run_changes_nothing(pc):
    known = md5(pc / FILE)
    configure(pc, known)
    first = (pc / FILE).stat().st_mtime_ns
    assert configure(pc, known).returncode == 0
    assert (pc / FILE).stat().st_mtime_ns == first


def test_only_checksums_raye_shipped_and_never_the_new_one():
    named = set(re.findall(r"\b[0-9a-f]{32}\b", BLOCK.search(POSTINST.read_text())[0]))
    assert named == SHIPPED
    assert md5(NEW) not in named


def test_it_runs_before_the_menu_is_written():
    text = POSTINST.read_text()
    assert BLOCK.search(text).end() < text.index("&& update-grub; then")


def test_the_copy_is_the_file_itself():
    assert "release/grub/32_raye_other_systems debian/raye-system/" + COPY in (TOP / "debian/rules").read_text()
