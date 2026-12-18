# SPDX-License-Identifier: GPL-3.0-or-later
"""Killing an app is the last resort: the kernel keeps reclaiming into zram
while swap is free. On 2026-12-18 an owner's 16 GB PC had claude-desktop
killed with 4.6 GB of swap free, by an order-3 kernel allocation that found
no free block (min_ttl_ms 1000, min_free_kbytes lowered to 15 MB,
watermark_scale_factor 10)."""
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
TUNING = HERE.parent
BASE = TUNING.parents[1]
PATHS = (BASE / "debian" / "raye-release-paths").read_text()


def sysctl(name):
    text = (TUNING / "90-raye.conf").read_text()
    m = re.search(r"^-?" + re.escape(name) + r"\s*=\s*(\S+)\s*$", text, re.M)
    return m and m.group(1)


def test_recently_used_pages_can_be_swapped():
    # min_ttl_ms > 0 makes reclaim give up (and the OOM killer run) rather
    # than swap out what was used in the last N ms, with swap still free
    text = (TUNING / "raye-mglru.conf").read_text()
    assert "w /sys/kernel/mm/lru_gen/min_ttl_ms - - - - 0" in text


def test_kswapd_keeps_headroom():
    # 1.25 % of RAM between the watermarks: kswapd swaps out before an
    # allocation has to wait, and zram and high-order blocks find memory
    assert sysctl("vm.watermark_scale_factor") == "125"


def test_the_kernels_free_reserve_is_not_lowered():
    # the kernel sizes min_free_kbytes to keep blocks for high-order
    # allocations (huge pages on); lowering it cost exactly those
    assert "release/tuning/raye-min-free" not in PATHS
    assert not (TUNING / "raye-min-free").exists()
    postinst = (BASE / "debian" / "raye-system.postinst").read_text()
    assert "deb-systemd-helper purge raye-min-free.service" in postinst


def test_the_kernels_upstream_compaction_defaults():
    # the Raye 7.3 kernel turns both off by default (raye-desktop-defaults
    # patch); without them free memory breaks into single pages and a
    # multi-page kernel allocation ends a program with swap still free
    assert sysctl("vm.compaction_proactiveness") == "20"
    assert sysctl("vm.watermark_boost_factor") == "15000"
