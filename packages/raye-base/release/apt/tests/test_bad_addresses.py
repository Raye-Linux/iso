# SPDX-License-Identifier: GPL-3.0-or-later
"""An address no server can have never reaches apt.

A tester had "http://jp.//ubuntu.com" as Ubuntu mirror, and "universe" was
missing (2026-12). The generator does not make such an address for any time
zone, but it copied one from ubuntu.list or from the country's list as it was."""
import re
import subprocess

import pytest

from test_country_mirror import APT, Machine, uris
from test_mirror_speed import Fast
from test_ubuntu_mirrors import NEARBY, SECURITY_NEARBY, STOCK

ARCH = "http://archive.ubuntu.com/ubuntu/"
SEC = "http://security.ubuntu.com/ubuntu/"
SEEN = "http://jp.//ubuntu.com"
IMPOSSIBLE = [SEEN, SEEN + "/ubuntu/", "http:///ubuntu/", "http://jp./ubuntu/", "http://.jp/ubuntu/",
              "http://a..b.com/ubuntu/", "http://-a.com/ubuntu/", "jp", "<html>", "http://a b/ubuntu/",
              "http://%s.archive.ubuntu.com/ubuntu/", "http://x.org/ubuntu/?a=1", "http://x.org:port/ubuntu/"]


@pytest.fixture
def m(tmp_path):
    return Machine(tmp_path)


def sources(m, text):
    src = m.root / "etc/apt/sources.list.d/ubuntu.sources"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(text)
    return src


@pytest.mark.parametrize("address", IMPOSSIBLE)
def test_a_list_with_only_an_impossible_address_becomes_ubuntus_own(m, address):
    for name in ("ubuntu.list", "ubuntu-security.list"):
        (m.mirrors / name).write_text(address + "\tpriority:1\n")
    assert m.run("--refresh").returncode == 0
    assert uris(m.nearby)[0] == ARCH and len(uris(m.nearby)) == 4
    assert uris(m.security)[0] == SEC and len(uris(m.security)) == 4


def test_the_good_servers_of_a_list_stay_first_and_ubuntus_own_follow(m):
    (m.mirrors / "ubuntu.list").write_text(
        SEEN + "\tpriority:1\nhttp://mirror.example.net/ubuntu\tpriority:2\n")
    r = m.run("--refresh")
    assert uris(m.nearby)[:2] == ["http://mirror.example.net/ubuntu/", ARCH]
    assert SEEN in r.stderr


@pytest.mark.parametrize("address", [
    "http://nas/ubuntu/", "http://localhost:3142/ubuntu/", "http://10.0.0.2/ubuntu/", "http://[fd00::1]:80/ubuntu/",
    "https://user:pw@mirror.example.net/ubuntu/", "ftp://mirror.example.net/ubuntu/", "file:/srv/ubuntu/",
    "file:///srv/ubuntu/"])
def test_a_persons_own_server_is_kept_alone(m, address):
    (m.mirrors / "ubuntu.list").write_text(address + "\tpriority:1\n")
    m.run("--refresh")
    assert uris(m.nearby) == [address]


def test_a_list_written_on_windows_is_read(m):
    (m.mirrors / "ubuntu.list").write_bytes(b"http://mirror.example.net/ubuntu/\r\n")
    m.run("--refresh")
    assert uris(m.nearby) == ["http://mirror.example.net/ubuntu/"]
    assert b"\r" not in m.nearby.read_bytes()


def test_impossible_addresses_in_the_countrys_list_are_left_out(tmp_path):
    f = Fast(tmp_path)
    extra = [a for a in IMPOSSIBLE if a.startswith("http")]
    (tmp_path / "country").write_text("\n".join(extra + ["http://jp/ubuntu/", "http://ok.example.org/ubuntu"]) + "\n")
    f.set_speeds({a.rstrip("/") + "/": 9_000_000 for a in extra + ["http://jp", "http://jp/ubuntu/",
                                                                 "http://ok.example.org/ubuntu"]} | {ARCH: 1})
    f.mirror_answers()
    asked = tmp_path / "country-list"
    asked.write_text('#!/bin/sh\ncat "%s"\n' % (tmp_path / "country"))
    asked.chmod(0o755)
    assert f.run("--refresh", RAYE_MIRROR_LIST=str(asked)).returncode == 0
    good = re.compile(r"^http://([a-z]+\.)+(com|org)/ubuntu/$")
    assert uris(f.nearby)[0] == "http://ok.example.org/ubuntu/"
    assert [u for u in uris(f.nearby) + uris(f.security) if not good.match(u)] == []


def test_an_impossible_address_in_ubuntu_sources_is_repaired(m):
    broken = STOCK.replace("http://archive.ubuntu.com/ubuntu\n", SEEN + "\n", 1).replace(
        "Components: main restricted universe multiverse", "Components: main restricted", 1)
    src = sources(m, broken)
    assert m.run("--refresh").returncode == 0
    stanza = src.read_text().split("\n\n")[0]
    assert "URIs: " + NEARBY in stanza
    assert "Components: main restricted universe multiverse" in stanza
    assert (m.root / "var/lib/raye-system/ubuntu.sources.before-repair").read_text() == broken
    once = src.read_text()
    m.run("--refresh")
    assert src.read_text() == once


def test_an_impossible_security_address_goes_to_the_security_list(m):
    src = sources(m, STOCK.replace("http://security.ubuntu.com/ubuntu", SEEN))
    m.run("--refresh")
    assert "URIs: " + SECURITY_NEARBY in src.read_text().split("\n\n")[1]


@pytest.mark.parametrize("text", [
    STOCK.replace("http://archive.ubuntu.com/ubuntu", "http://nas/ubuntu"),
    STOCK.replace(" universe multiverse", ""),
    STOCK.replace("http://archive.ubuntu.com/ubuntu", "cdrom:[Raye]/")])
def test_what_a_person_chose_in_ubuntu_sources_is_not_touched(m, text):
    src = sources(m, text)
    m.run("--refresh")
    assert src.read_text() == text


def test_repair_asks_no_server(m):
    src = sources(m, STOCK.replace("http://archive.ubuntu.com/ubuntu", SEEN))
    m.run("--refresh"); m.calls.unlink(missing_ok=True)
    src.write_text(STOCK.replace("http://archive.ubuntu.com/ubuntu", SEEN))
    assert m.run("--repair").returncode == 0
    assert SEEN not in src.read_text()
    assert not m.calls.exists()


SHIPPED = (APT / "raye.sources").read_text()
# what "add-apt-repository universe" makes of it (0.120.2, seen in a VM on 2026-12-23): apt then
# says that Raye's archive "doesn't have the component 'universe'" and that main is there twice
UNIVERSE = SHIPPED + """
#Added by software-properties
Types: deb
URIs: mirror+file:/etc/apt/mirrors/raye.list
Suites: resolute
Components: universe main
"""


@pytest.mark.parametrize("text", [
    UNIVERSE,
    SHIPPED.replace("Components: main", "Components: main universe"),
    SHIPPED.replace("Suites: resolute", "Suites: resolute resolute-proposed")])
def test_ubuntus_parts_leave_the_raye_archive_again(m, text):
    src = m.root / "etc/apt/sources.list.d/raye.sources"
    src.parent.mkdir(parents=True)
    src.write_text(text)
    assert m.run("--repair").returncode == 0
    # as shipped, to the letter: dpkg must not ask about the file later
    assert src.read_text() == SHIPPED


@pytest.mark.parametrize("text", [
    SHIPPED, SHIPPED + "Enabled: no\n", SHIPPED.replace("resolute\n", "resolute-beta\n"),
    SHIPPED + "\nTypes: deb\nURIs: http://ppa.example.net/x/\nSuites: resolute\nComponents: main universe\n"])
def test_other_changes_to_the_raye_source_stay(m, text):
    src = m.root / "etc/apt/sources.list.d/raye.sources"
    src.parent.mkdir(parents=True)
    src.write_text(text)
    m.run("--repair")
    assert src.read_text() == text
