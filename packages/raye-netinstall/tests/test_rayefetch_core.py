# SPDX-License-Identifier: GPL-3.0-or-later
"""The net install's download: what apt said decides, and a line that comes
back is waited for. The apt lines were taken from apt 3.2.2 on 2026-12-22."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "usr/lib/calamares/modules/rayefetch"))
import rayefetch_core as core  # noqa: E402

GONE = ("E: Failed to fetch https://raye-linux.github.io/packages/pool/main/r/raye-wine/raye-wine_11.22-1%7eraye7_amd64.deb"
        "  404  Not Found [IP: 185.199.108.153 443]")
CUT = ("E: Failed to fetch http://127.0.0.4:8103/obj/raye-update_3.0.0.alpha4_amd64.deb?sig=a%2Bb&se=1"
       "  Connection timed out [IP: 127.0.0.4 8103]")
CHANGED = "E: Failed to fetch http://127.0.0.4:8103/obj/raye-regedit_1.0.3_amd64.deb?sig=a%2Bb&se=1  Hash Sum mismatch"


@pytest.mark.parametrize("lines, expected", [
    ([GONE], core.MISSING),
    ([CUT], core.NET),
    ([CHANGED], core.CHANGED),
    (["W: Failed to fetch mirror+file:/x/dists/resolute/InRelease  Could not resolve 'archive.ubuntu.com'"], core.NET),
    (["E: The repository 'http://x resolute InRelease' is not signed."], core.SIGNATURE),
    (["E: You don't have enough free space in /var/cache/apt/archives/."], core.FULL),
    (["E: Unable to locate package raye-desktop"], core.BROKEN),
    (["E: Sub-process /usr/bin/dpkg returned an error code (1)"], core.BROKEN),
    # what a package prints while it installs names nothing
    (["Setting up error-404 (1.0) ... Connection refused", "E: odd"], core.UNKNOWN),
])
def test_the_cause_is_read_from_the_error(lines, expected):
    assert core.cause(lines) == expected


def test_a_full_disk_wins_over_the_download_it_stopped():
    assert core.cause([CUT, "E: Write error - write (28: No space left on device)"]) == core.FULL


def test_missing_files_are_named_once_and_without_the_signed_address():
    assert core.lost_files([GONE, CUT, CUT]) == ["raye-wine_11.22-1~raye7_amd64.deb",
                                                       "raye-update_3.0.0.alpha4_amd64.deb"]


def test_progress_moves_inside_the_share_of_its_part():
    assert core.progress("dlstatus:12:50.0000:Retrieving file 12 of 30", (0.0, 0.5)) == 0.25
    assert core.progress("pmstatus:raye-base:100.0:Installed raye-base", (0.5, 1.0)) == 1.0
    assert core.progress("pmstatus:libc6:amd64:40.0:Unpacking", (0.0, 1.0)) == pytest.approx(0.4)
    assert core.progress("Get:1 http://x", (0.0, 1.0)) is None


def test_a_package_list_with_an_option_in_it_is_refused():
    assert core.packages("# all\nraye-desktop\nhtop # tool\n") == ["raye-desktop", "htop"]
    with pytest.raises(ValueError):
        core.packages("raye-desktop\n--allow-unauthenticated\n")
    with pytest.raises(ValueError):
        core.packages("# nothing\n")


def test_a_line_that_moves_is_never_given_up_on():
    wait = core.Patience(600, now=0)
    for minute in range(120):
        assert wait.pause(have=minute, now=minute * 500) is not None


def test_a_dead_line_is_given_up_after_the_limit():
    wait = core.Patience(600, now=0)
    assert wait.pause(5, 10) == 2
    assert wait.pause(5, 20) == 4
    assert wait.pause(5, 500) == 8
    assert wait.pause(5, 611) is None


def test_the_kernel_of_the_day_is_looked_up():
    assert core.versioned(["linux-image-raye", "  Depends: linux-image-7.3.8-r1-raye", "  Depends: kmod",
                           "  Depends: linux-modules-broadcom-sta-7.3.8-r1-raye"]) == [
        "linux-image-7.3.8-r1-raye", "linux-modules-broadcom-sta-7.3.8-r1-raye"]
