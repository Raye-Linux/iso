# SPDX-License-Identifier: GPL-3.0-or-later
"""Ubuntu's servers are tried fastest first, by a measurement made on this
machine, because archive.ubuntu.com answers from many servers and some are
slow: a download measured at 218 kB/s from it while ca.archive.ubuntu.com
gave 18 MB/s on the same line."""
import os
import subprocess

import pytest

from test_country_mirror import APT, SCRIPT, Machine, uris

CA = "http://ca.archive.ubuntu.com/ubuntu/"
US = "http://us.archive.ubuntu.com/ubuntu/"
ARCH = "http://archive.ubuntu.com/ubuntu/"
GB = "http://gb.archive.ubuntu.com/ubuntu/"
SEC = "http://security.ubuntu.com/ubuntu/"


class Fast(Machine):
    """A machine whose speed measurement reads /speeds (url<TAB>bytes/s)."""

    def __init__(self, root, zone="America/Toronto"):
        super().__init__(root, zone)
        self.speeds = root / "speeds"
        self.measured = root / "speed-calls"
        self.speed = root / "speed"
        self.speed.write_text(
            '#!/bin/sh\necho "$1" >> "%s"\n'
            'awk -F"\\t" -v u="$1" \'$1 == u { print $2; f = 1 } END { exit !f }\' "%s"\n'
            % (self.measured, self.speeds))
        self.speed.chmod(0o755)
        self.set_speeds({})

    def set_speeds(self, table):
        self.speeds.write_text("".join("%s\t%d\n" % kv for kv in table.items()))

    def run(self, *args, **env):
        e = dict(os.environ, DPKG_ROOT=str(self.root), RAYE_MIRROR_PROBE=str(self.probe),
                 RAYE_MIRROR_SPEED=str(self.speed), **env)
        return subprocess.run(["sh", str(SCRIPT), *args], env=e, capture_output=True,
                              text=True, timeout=60)

    def measured_urls(self):
        return self.measured.read_text().split() if self.measured.exists() else []


@pytest.fixture
def f(tmp_path):
    return Fast(tmp_path)


SLOW_ARCHIVE = {ARCH: 200_000, CA: 18_000_000, US: 17_000_000, GB: 5_000_000, SEC: 1_500_000}


def test_the_fastest_server_goes_first(f):
    f.set_speeds(SLOW_ARCHIVE)
    assert f.run("--refresh").returncode == 0
    assert uris(f.nearby) == [CA, US, GB, ARCH]
    # security.ubuntu.com is a server too: it is ranked, not pinned first
    assert uris(f.security) == [CA, US, GB, SEC]


def test_ubuntu_us_archive_is_one_of_the_shipped_servers(f):
    for name in ("ubuntu-mirrors.list", "ubuntu-security-mirrors.list"):
        assert US in (APT / name).read_text()


def test_a_server_that_does_not_answer_goes_last_not_missing(f):
    f.set_speeds({CA: 18_000_000, GB: 5_000_000, US: 0})
    f.run("--refresh")
    got = uris(f.nearby)
    assert got[:2] == [CA, GB]
    assert set(got) == {ARCH, CA, US, GB}


def test_nothing_measured_keeps_the_shipped_order(f):
    f.set_speeds({})
    f.run("--refresh")
    assert uris(f.nearby) == [ARCH, CA, US, GB]


def test_every_server_keeps_its_own_priority(f):
    f.set_speeds(SLOW_ARCHIVE)
    f.run("--refresh")
    for p in (f.nearby, f.security):
        n = len(uris(p))
        assert [m for _, m in __import__("test_country_mirror").lines(p)] == \
            ["priority:%d" % i for i in range(1, n + 1)]


def test_the_measurement_is_kept_for_hours_not_taken_at_every_update(f):
    f.set_speeds(SLOW_ARCHIVE)
    f.run("--refresh")
    first = len(f.measured_urls())
    assert first >= 4
    f.run("--refresh")
    assert len(f.measured_urls()) == first
    stamp = f.root / "var/lib/raye-system/ubuntu-speed"
    old = stamp.stat().st_mtime - 7 * 3600
    os.utime(stamp, (old, old))
    f.run("--refresh")
    assert len(f.measured_urls()) > first


def test_a_server_the_owner_added_is_ranked_not_dropped(f):
    own = "http://mirror.example.org/ubuntu/"
    (f.mirrors / "ubuntu.list").write_text(
        "%s\tpriority:1\n%s\tpriority:2\n" % (ARCH, own))
    f.set_speeds({ARCH: 100_000, own: 9_000_000})
    f.run("--refresh")
    assert uris(f.nearby) == [own, ARCH]


def test_the_owner_can_switch_the_ranking_off(f):
    f.set_speeds(SLOW_ARCHIVE)
    (f.mirrors / "no-speed-ranking").write_text("")
    f.run("--refresh")
    assert uris(f.nearby) == [ARCH, CA, US, GB]
    assert f.measured_urls() == []


def test_a_failing_measurement_never_stops_the_update(f):
    f.speed.write_text("#!/bin/sh\nexit 3\n")
    r = f.run("--refresh")
    assert r.returncode == 0
    assert uris(f.nearby) == [ARCH, CA, US, GB]
