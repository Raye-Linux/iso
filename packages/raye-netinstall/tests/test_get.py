# SPDX-License-Identifier: GPL-3.0-or-later
"""What raye-netinstall takes from the packages, and when it refuses to start."""
import importlib.machinery
import importlib.util
import pathlib
import sys

import pytest

PACKAGE = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(PACKAGE / "usr/lib/raye-textsetup"))


@pytest.fixture
def get():
    path = str(PACKAGE / "usr/libexec/raye-netinstall")
    spec = importlib.util.spec_from_loader("raye_get", importlib.machinery.SourceFileLoader("raye_get", path))
    made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    return made


def test_only_apts_own_files_are_taken_from_the_system_packages(get):
    good = ("etc/apt/sources.list.d/raye.sources", "etc/apt/mirrors/raye.list", "etc/apt/preferences.d/raye-pins.pref",
            "usr/share/keyrings/raye-archive-keyring.gpg", "usr/libexec/raye-ubuntu-mirrors")
    bad = ("etc/apt/sources.list.d/raye-mesa-fresh.sources", "etc/apt/apt.conf.d/52raye-unattended-upgrades",
           "usr/lib/os-release", "etc/passwd")
    assert all(get.APT_PARTS.match("./" + name) for name in good)
    assert not any(get.APT_PARTS.match("./" + name) for name in bad)


@pytest.mark.parametrize("text, fits", [("1\n", True), ("0\n", False), ("9\n", False), ("x", False)])
def test_first_screens_of_another_number_are_refused(get, tmp_path, text, fits):
    (tmp_path / "number").write_text(text)
    assert get.starter_fits(str(tmp_path / "number")) is fits
    assert not get.starter_fits(str(tmp_path / "gone"))


NUMBER = PACKAGE.parent.parent / "netinstall/starter/number"


@pytest.mark.skipif(not NUMBER.exists(), reason="built outside the iso tree")
def test_the_iso_of_this_tree_has_a_number_this_package_accepts(get):
    assert get.starter_fits(str(NUMBER))


def test_the_bar_shows_megabytes_of_megabytes(get, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(get, "LOG", str(tmp_path / "log"))
    bar = get.Bar(get.WORDS["fr"])
    bar.title(get.LOADING, 200_000_000)
    bar(0.25)
    assert "50 / 200 MB" in capsys.readouterr().out


def test_every_language_has_all_the_words(get):
    assert all(len(words) == len(get.WORDS["en"]) for words in get.WORDS.values())


def test_accessibility_is_only_downloaded_when_asked_for(get, monkeypatch):
    monkeypatch.setattr(get, "HERE", str(PACKAGE / "share"))
    assert get.lists("window") == ["live-common.list", "live-window.list"]
    asked = get.lists("window", "large,reader,osk")
    assert {"orca", "plasma-keyboard"} <= {name for file in asked for name in get.names(file)}
    assert get.lists("text", "reader") == ["live-common.list"]
