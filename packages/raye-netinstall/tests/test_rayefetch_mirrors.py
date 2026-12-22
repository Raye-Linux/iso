# SPDX-License-Identifier: GPL-3.0-or-later
"""The servers of the net install: timed, put in order, changed in the middle."""
import pathlib
import shutil
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "usr/lib/calamares/modules/rayefetch"))
import mirrors  # noqa: E402

A, B, C = "https://a.example/apt/", "https://b.example/packages/", "http://c.example:81/x/"
SHOWN = f"# servers\n{A}\tpriority:1\n{B}\tpriority:2\nftp://no.example/\nhttps://bad;rm/\n"


def timed(urls, seen):
    return mirrors.measure(urls, lambda url: seen[url][0], lambda url: "", lambda url, name: seen[url][1])


def test_the_list_is_read_in_its_order_and_only_web_addresses_count():
    assert mirrors.servers(SHOWN) == [A, B]
    assert mirrors.servers(mirrors.written([B, A])) == [B, A]


def test_the_fastest_up_to_date_server_goes_first_and_none_is_dropped():
    seen = {A: (200, 5.0), B: (100, 900.0), C: (0, 0)}
    assert timed([C, B, A], seen) == ([A, B, C], 5.0)
    assert timed([A, B], {A: (200, 5.0), B: (200, 9.0)}) == ([B, A], 9.0)


def test_the_order_of_the_list_stays_when_nobody_answers():
    assert timed([B, A], {A: (0, 0), B: (0, 0)}) == ([B, A], 0)


def test_a_server_that_gave_a_wrong_file_goes_last():
    lines = ["E: Failed to fetch https://a.example/apt/pool/main/x.deb  Hash Sum mismatch", "Get:1 http://c.example:81"]
    assert mirrors.blamed(lines) == {"a.example"}
    assert mirrors.after([A, B, C], {"a.example"}) == [B, C, A]


def test_the_date_of_an_index_is_read():
    assert mirrors.dated("Suite: x\nDate: Tue, 22 Dec 2026 09:00:00 UTC\n") == 1797930000
    assert mirrors.dated("<html>") == 0 == mirrors.dated("Date: yesterday\n")


def test_a_crawling_download_is_noticed_after_a_whole_window():
    pace = mirrors.Pace(best=1000, window=60, share=0.1)
    assert not any(pace.crawls(10 * at, at) for at in range(0, 60, 5))
    assert pace.crawls(600, 60)


def test_a_download_that_moves_is_left_alone():
    pace = mirrors.Pace(best=1000, window=60, share=0.1)
    assert not any(pace.crawls(200 * at, at) for at in range(0, 600, 5))


def test_nothing_is_called_slow_when_nothing_was_measured():
    pace = mirrors.Pace(best=0)
    assert not any(pace.crawls(0, at) for at in range(0, 600, 5))


@pytest.mark.skipif(not shutil.which("curl"), reason="needs curl")
def test_a_server_that_refuses_is_silent_and_not_an_error():
    assert mirrors.date_of("http://127.0.0.1:9/") == 0 == mirrors.speed_of("http://127.0.0.1:9/", "x")
    assert mirrors.index_of("http://127.0.0.1:9/") == ""


def test_servers_are_timed_with_a_real_package_and_not_with_the_small_index():
    index = "Package: a\nFilename: pool/a_1.deb\nSize: 900\n\n" \
            "Package: b\nFilename: pool/b_1%3a2+x~1.deb\nSize: 5000000\n\nPackage: c\nFilename: pool/c.deb\nSize: 99000000\n"
    assert mirrors.sample(index) == "pool/b_1%3a2+x~1.deb"
    assert mirrors.sample("") == mirrors.INDEX
