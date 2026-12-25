# SPDX-License-Identifier: GPL-3.0-or-later
"""The boot menu starts the newest kernel whose start file is whole."""
import pathlib
import subprocess

HERE = pathlib.Path(__file__).resolve().parent.parent / "start-file"
CFG = HERE / "64-raye-start-file.cfg"
NEW, MID, OLD = "7.10.0-3-generic", "7.3.0-23-generic", "6.12.119-raye"


def top_level(tmp_path, files, before="", kernels=(NEW, MID, OLD)):
    boot = tmp_path / "boot"
    boot.mkdir()
    for k in kernels:
        (boot / f"vmlinuz-{k}").write_text("kernel")
    for k, text in files.items():
        (boot / f"initrd.img-{k}").write_text(text)
    check = tmp_path / "check"
    check.write_text('#!/bin/sh\ncase $(cat "$1") in cut) exit 3;; broken) exit 1;; esac\n')
    check.chmod(0o755)
    r = subprocess.run(["sh", "-euc", f'{before}\n. {CFG}\necho "[${{GRUB_TOP_LEVEL:-}}]"'],
                       env={"PATH": "/usr/bin:/bin", "RAYE_BOOT_DIR": str(boot), "RAYE_START_FILE_CHECK": str(check)},
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip().strip("[]").replace(f"{boot}/", ""), r.stderr


def test_nothing_changes_when_the_newest_is_whole(tmp_path):
    assert top_level(tmp_path, {NEW: "ok", MID: "ok", OLD: "ok"}) == ("", "")


def test_a_kernel_without_a_start_file_is_not_the_default(tmp_path):
    top, said = top_level(tmp_path, {MID: "ok", OLD: "ok"})
    assert top == f"vmlinuz-{MID}"
    assert NEW in said


def test_a_cut_start_file_is_not_the_default(tmp_path):
    assert top_level(tmp_path, {NEW: "cut", MID: "ok", OLD: "ok"})[0] == f"vmlinuz-{MID}"


def test_the_first_whole_one_is_taken(tmp_path):
    assert top_level(tmp_path, {NEW: "cut", OLD: "ok"})[0] == f"vmlinuz-{OLD}"


def test_nothing_changes_when_none_is_whole(tmp_path):
    assert top_level(tmp_path, {NEW: "cut"})[0] == ""


def test_a_check_that_cannot_run_changes_nothing(tmp_path):
    assert top_level(tmp_path, {NEW: "broken", MID: "ok"})[0] == ""


def test_the_choice_of_the_owner_of_the_pc_wins(tmp_path):
    assert top_level(tmp_path, {MID: "ok"}, before="GRUB_TOP_LEVEL=/boot/mine")[0] == "/boot/mine"


def test_no_kernel_at_all(tmp_path):
    assert top_level(tmp_path, {}, kernels=())[0] == ""


def test_it_ships_in_raye_system():
    lines = [line.split() for line in (HERE.parents[2] / "debian" / "raye-release-paths").read_text().splitlines()]
    assert ["raye-system", "release/boot/start-file/64-raye-start-file.cfg",
            "etc/default/grub.d/64-raye-start-file.cfg"] in lines
