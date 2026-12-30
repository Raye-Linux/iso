# SPDX-License-Identifier: GPL-3.0-or-later
"""A cut start file is never reported as a good one to update-initramfs."""
import bz2
import gzip
import lzma
import os
import pathlib
import shutil
import subprocess

import pytest

HERE = pathlib.Path(__file__).resolve().parent.parent / "start-file"
WRAPPER = HERE / "3cpio"
CHECK = HERE / "raye-start-file-check"
CONF = HERE / "raye-start-file"
MAGIC = b"070701"


def entry(name, data=b""):
    name = name.encode() + b"\0"
    fields = [1, 0o100644, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name), 0]
    head = MAGIC + b"".join(b"%08X" % f for f in fields) + name
    return head + b"\0" * (-len(head) % 4) + data + b"\0" * (-len(data) % 4)


def cpio(files):
    raw = b"".join(entry(n, d) for n, d in files.items()) + entry("TRAILER!!!")
    return raw + b"\0" * (-len(raw) % 512)


def zstd(data):
    return subprocess.run(["zstd", "-1", "-q"], input=data, capture_output=True, check=True).stdout


PLAIN = cpio({"kernel/x86/microcode/GenuineIntel.bin": b"m" * 5001}) + cpio({"a.ko.zst": b"k" * 7000})
HAS_ZSTD = shutil.which("zstd") is not None
GOOD = PLAIN + (zstd(cpio({"init": os.urandom(300000)})) if HAS_ZSTD
                else cpio({"init": os.urandom(300000)}))


def check(tmp_path, data):
    p = tmp_path / "initrd"
    p.write_bytes(data)
    return subprocess.run(["python3", "-I", str(CHECK), str(p)],
                          capture_output=True, text=True, timeout=20)


def test_a_whole_file_passes(tmp_path):
    r = check(tmp_path, GOOD)
    assert r.returncode == 0, r.stderr


@pytest.mark.skipif(not HAS_ZSTD, reason="zstd command is not installed")
@pytest.mark.parametrize("cut", [1, 100, 150000, 299000, 306000, 310000, 312000])
def test_a_cut_file_is_found(tmp_path, cut):
    assert check(tmp_path, GOOD[:-cut]).returncode == 3


def test_an_empty_file_is_found(tmp_path):
    assert check(tmp_path, b"").returncode == 3


def test_only_plain_archives_pass(tmp_path):
    assert check(tmp_path, PLAIN).returncode == 0


@pytest.mark.skipif(not HAS_ZSTD, reason="zstd command is not installed")
def test_a_truncated_zstd_layer_is_found(tmp_path):
    assert check(tmp_path, GOOD[:-100]).returncode == 3


def test_unknown_compression_is_rejected(tmp_path):
    assert check(tmp_path, PLAIN + b"unknown compression").returncode == 3


@pytest.mark.parametrize("compress", [gzip.compress, bz2.compress, lzma.compress])
def test_supported_compressed_layers_are_read_to_the_end(tmp_path, compress):
    layer = compress(cpio({"init": b"contents"}))
    assert check(tmp_path, PLAIN + layer).returncode == 0


@pytest.mark.parametrize("compress", [gzip.compress, bz2.compress, lzma.compress])
def test_truncated_supported_compressed_layers_are_rejected(tmp_path, compress):
    layer = compress(cpio({"init": b"contents"}))
    assert check(tmp_path, PLAIN + layer[:-5]).returncode == 3


def test_damaged_compressed_layer_is_not_accepted(tmp_path):
    assert check(tmp_path, PLAIN + b"\x1f\x8b" + b"x" * 100).returncode == 3


def wrap(tmp_path, body, out, args=("--create", "-C", "x"), checker=None):
    real = tmp_path / "real-3cpio"
    real.write_text("#!/bin/sh\n" + body)
    real.chmod(0o755)
    env = dict(os.environ, RAYE_3CPIO=str(real), RAYE_START_FILE_CHECK=str(checker or CHECK))
    with open(out, "wb") as f:
        return subprocess.run(["bash", str(WRAPPER), *args], env=env, stdin=subprocess.DEVNULL,
                              stdout=f, stderr=subprocess.PIPE, text=True, timeout=20)


def source(tmp_path, data=GOOD):
    p = tmp_path / "data"
    p.write_bytes(data)
    return p


@pytest.mark.skipif(os.name != "posix", reason="the wrapper tests need bash and /dev/full")
def test_a_good_build_is_written_unchanged(tmp_path):
    r = wrap(tmp_path, f"cat {source(tmp_path)}", tmp_path / "out")
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "out").read_bytes() == GOOD


@pytest.mark.skipif(os.name != "posix", reason="the wrapper tests need bash and /dev/full")
def test_a_full_disk_is_an_error_even_when_3cpio_says_success(tmp_path):
    r = wrap(tmp_path, f"cat {source(tmp_path)}; exit 0", "/dev/full")
    assert r.returncode != 0
    assert "No space left on device" in r.stderr


@pytest.mark.skipif(os.name != "posix", reason="the wrapper tests need bash and /dev/full")
def test_a_file_cut_by_3cpio_itself_is_an_error(tmp_path):
    r = wrap(tmp_path, f"head -c 100000 {source(tmp_path)}; exit 0", tmp_path / "out")
    assert r.returncode != 0
    assert "No space left" not in r.stderr


@pytest.mark.skipif(os.name != "posix", reason="the wrapper tests need bash and /dev/full")
def test_the_error_of_3cpio_is_kept(tmp_path):
    assert wrap(tmp_path, f"cat {source(tmp_path)}; exit 7", tmp_path / "out").returncode != 0


@pytest.mark.skipif(os.name != "posix", reason="the wrapper tests need bash and /dev/full")
def test_a_check_that_cannot_run_does_not_stop_the_build(tmp_path):
    broken = tmp_path / "no-such-check"
    assert wrap(tmp_path, f"cat {source(tmp_path)}", tmp_path / "out", checker=broken).returncode == 0


@pytest.mark.skipif(os.name != "posix", reason="the wrapper tests need bash and /dev/full")
def test_other_uses_of_3cpio_go_straight_through(tmp_path):
    r = wrap(tmp_path, 'echo "$@"; exit 5', tmp_path / "out", args=("-t", "a b"))
    assert r.returncode == 5
    assert (tmp_path / "out").read_text() == "-t a b\n"


@pytest.mark.skipif(os.name != "posix", reason="mkinitramfs hook uses a POSIX shell")
def test_mkinitramfs_finds_the_wrapper_first(tmp_path):
    r = subprocess.run(["sh", "-euc", f". {CONF}; echo $PATH"], env={"PATH": "/usr/bin:/sbin:/bin"},
                       capture_output=True, text=True)
    assert r.stdout.strip() == "/usr/libexec/raye-start-file:/usr/bin:/sbin:/bin"


def test_it_ships_in_raye_system():
    lines = [line.split() for line in (HERE.parents[2] / "debian" / "raye-release-paths").read_text().splitlines()]
    for src, dest in (("3cpio", "usr/libexec/raye-start-file/3cpio"),
                      ("raye-start-file-check", "usr/libexec/raye-start-file/raye-start-file-check"),
                      ("raye-start-file", "usr/share/initramfs-tools/conf-hooks.d/raye-start-file")):
        assert ["raye-system", f"release/boot/start-file/{src}", dest] in lines
