# SPDX-License-Identifier: GPL-3.0-or-later
"""Every apt source Raye ships names its architectures, so that apt, with
i386 enabled for Steam and Wine, never asks an amd64-only archive for i386
and never prints "Skipping acquire of configured file ... i386"."""
import importlib.util
import pathlib
import sys

TOP = pathlib.Path(__file__).resolve().parents[3]
APT = TOP / "release/apt"
SOURCES_DIR = "etc/apt/sources.list.d/"

spec = importlib.util.spec_from_file_location("raye_release", TOP / "debian/raye_release.py")
rr = importlib.util.module_from_spec(spec)
sys.modules.setdefault("raye_release", rr)
spec.loader.exec_module(rr)


def stanzas(text):
    out, cur = [], {}
    for line in text.splitlines() + [""]:
        if line.startswith("#"):
            continue
        if not line.strip():
            if cur:
                out.append(cur)
            cur = {}
            continue
        key, _, value = line.partition(":")
        cur[key.strip()] = value.strip()
    return out


def shipped_sources():
    plan = rr.plan(TOP, strict=False)
    assert not plan.errors, plan.errors
    return [(path, dest) for path, dest, _, _ in plan.copies
            if dest.startswith(SOURCES_DIR) and dest.endswith((".sources", ".list"))]


def test_raye_ships_the_mozilla_source():
    dests = [dest for _, dest in shipped_sources()]
    assert SOURCES_DIR + "mozilla.sources" in dests


def test_every_shipped_source_names_its_architectures():
    for path, dest in shipped_sources():
        text = path.read_text()
        if dest.endswith(".list"):
            lines = [l for l in text.splitlines() if l.strip() and not l.startswith("#")]
            assert all("arch=" in l for l in lines), dest
            continue
        for stanza in stanzas(text):
            assert stanza.get("Architectures"), f"{dest}: no Architectures"


def test_mozilla_source_is_amd64_only():
    # packages.mozilla.org: "Architectures: all amd64 arm64". "all" is
    # implied by apt, so Firefox's language packs still come.
    (src,) = stanzas((APT / "mozilla.sources").read_text())
    assert src["Architectures"] == "amd64"
    assert src["URIs"] == "https://packages.mozilla.org/apt"
    assert src["Suites"] == "mozilla"
    assert src["Components"] == "main"
    assert src["Signed-By"] == "/usr/share/keyrings/mozilla-archive-keyring.asc"
