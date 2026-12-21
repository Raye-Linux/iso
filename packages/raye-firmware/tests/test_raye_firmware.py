"""Run by the package build: pytest tests"""
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pick", HERE / "pick-firmware.py")
pick = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pick)


@pytest.fixture
def root(tmp_path):
    ours = tmp_path / "usr/lib/raye-firmware"
    (ours / "a/b").mkdir(parents=True)
    (tmp_path / "usr/lib/firmware/a").mkdir(parents=True)
    (ours / "top.fw.zst").write_text("top")
    (ours / "a/b/deep.bin.zst").write_text("deep")
    (ours / "a/alias.bin.zst").symlink_to("b/deep.bin.zst")
    return tmp_path


def links(root, *args):
    return subprocess.run([str(HERE / "raye-firmware-links"), *args], check=True, text=True,
                          stdout=subprocess.PIPE, env={**os.environ, "DPKG_ROOT": str(root)}).stdout


def updates(root):
    up = root / "usr/lib/firmware/updates"
    return sorted(str(p.relative_to(up)) for p in up.rglob("*") if p.is_symlink()) if up.exists() else []


def test_missing_files_are_linked_and_readable(root):
    assert links(root) == "changed\n"
    assert updates(root) == ["a/alias.bin.zst", "a/b/deep.bin.zst", "top.fw.zst"]
    up = root / "usr/lib/firmware/updates"
    assert (up / "a/alias.bin.zst").read_text() == "deep"
    assert (up / "top.fw.zst").read_text() == "top"
    assert links(root) == "", "a second run has nothing to do"


@pytest.mark.parametrize("suffix", ["", ".zst", ".xz"])
def test_a_file_ubuntu_ships_later_wins(root, suffix):
    links(root)
    (root / ("usr/lib/firmware/top.fw" + suffix)).write_text("newer")
    assert links(root) == "changed\n"
    assert "top.fw.zst" not in updates(root)


def test_other_files_in_updates_are_left_alone(root):
    up = root / "usr/lib/firmware/updates/a"
    up.mkdir(parents=True)
    (up / "alias.bin.zst").write_text("the user's own")
    (up / "mine.zst").symlink_to("/somewhere/else.zst")
    links(root)
    assert (up / "alias.bin.zst").read_text() == "the user's own"
    links(root, "remove")
    assert (up / "alias.bin.zst").exists() and (up / "mine.zst").is_symlink()
    assert updates(root) == ["a/mine.zst"]


def test_a_file_dropped_from_the_package_loses_its_link(root):
    links(root)
    (root / "usr/lib/raye-firmware/top.fw.zst").unlink()
    links(root)
    assert "top.fw.zst" not in updates(root)


def test_a_link_always_brings_its_target():
    files, linked = {"x/new", "x/old"}, {"y/one": "x/new", "y/two": "x/old", "y/dead": "x/none"}
    assert pick.choose(["y/*"], files, linked, {"x/old"}) == \
        (["x/new", "x/old"], {"y/one": "x/new", "y/two": "x/old"})


def test_every_link_of_the_manifest_has_its_target():
    lines = [l.split("  ") for l in (HERE / "firmware.manifest").read_text().splitlines()[1:]]
    files = {l[1] for l in lines if l[0] != "link"}
    assert [l for l in lines if l[0] == "link" and l[2] not in files] == []


def test_unpacked_links_open_the_right_file(tmp_path):
    shutil.copy(HERE / "fetch-firmware.sh", tmp_path)
    (tmp_path / "upstream/x").mkdir(parents=True)
    (tmp_path / "upstream/x/real").write_text("data")
    (tmp_path / "firmware.manifest").write_text(
        "commit  %s  20260101\n%s  x/real\nlink  y/z/alias  x/real\n"
        % ("0" * 40, hashlib.sha256(b"data").hexdigest()))
    subprocess.run(["sh", str(tmp_path / "fetch-firmware.sh"), "--unpack", str(tmp_path / "out")], check=True)
    assert (tmp_path / "out/y/z/alias.zst").resolve(strict=True) == (tmp_path / "out/x/real.zst").resolve()


def test_removal_keeps_folders_that_are_not_ours(root):
    (root / "usr/lib/firmware/updates/theirs").mkdir(parents=True)
    links(root)
    links(root, "remove")
    assert [p.name for p in (root / "usr/lib/firmware/updates").iterdir()] == ["theirs"]


def test_whence_links_are_relative_to_their_folder():
    assert pick.links("Link: a/b.bin -> ../c/d.bin\nLink: a/e\\ f -> g\n") == {"a/b.bin": "c/d.bin", "a/e f": "a/g"}


def test_every_shipped_file_has_a_checksum_and_stays_inside():
    lines = (HERE / "firmware.manifest").read_text().splitlines()
    assert re.fullmatch(r"commit  [0-9a-f]{40}  \d{8}", lines[0])
    assert len(lines) > 1
    for line in lines[1:]:
        assert re.fullmatch(r"([0-9a-f]{64}|link)  \S+(  \S+)?", line), line
        assert all(not p.startswith("/") and ".." not in p.split("/") for p in line.split()[1:]), line


def test_a_changed_file_is_refused(tmp_path):
    shutil.copy(HERE / "fetch-firmware.sh", tmp_path)
    (tmp_path / "upstream").mkdir()
    (tmp_path / "upstream/f").write_text("good")
    (tmp_path / "firmware.manifest").write_text(
        "commit  %s  20260101\n%s  f\n" % ("0" * 40, hashlib.sha256(b"good").hexdigest()))
    check = ["sh", str(tmp_path / "fetch-firmware.sh"), "--check"]
    assert subprocess.run(check).returncode == 0
    (tmp_path / "upstream/f").write_text("bad")
    assert subprocess.run(check, stderr=subprocess.DEVNULL).returncode == 1
