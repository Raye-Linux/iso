# SPDX-License-Identifier: GPL-3.0-or-later
"""The screens frozen in the net install's ISO."""
import os
import pathlib
import subprocess
import sys
import types

import pytest

HERE = pathlib.Path(__file__).parent.parent
sys.path[:0] = [str(HERE / "starter"), str(HERE)]
import firmware  # noqa: E402
import main  # noqa: E402
import wifi  # noqa: E402
import words  # noqa: E402


def test_wifi_names_keep_their_colons_and_appear_once():
    assert wifi.networks("Caf\\:e:40:WPA2\nCaf\\:e:80:WPA3\n:90:WPA2\nOpen:20:\nbad\x1b[2J:99:WPA2\n") == [
        ("Caf:e", 80, wifi.WPA3), ("Open", 20, wifi.OPEN)]


@pytest.mark.parametrize("security, how", [
    ("WPA2", wifi.PERSONAL), ("WPA2 WPA3", wifi.PERSONAL), ("WPA3", wifi.WPA3), ("WPA2 802.1X", wifi.ENTERPRISE),
    ("", wifi.OPEN), ("OWE", wifi.OPEN), ("WEP", None)])
def test_a_network_is_joined_the_way_it_is_protected(security, how):
    assert wifi.kind(security) == how


def test_odd_names_and_passwords_reach_networkmanager_unchanged():
    text, _ = wifi.profile("a;b é", wifi.PERSONAL, key=" back\\slash;#", hidden=True, number="n")
    assert "ssid=97;59;98;32;195;169;\nhidden=true" in text
    assert "psk=\\sback\\\\slash;#" in text


def test_a_wifi_password_is_only_in_a_file_of_root_and_not_in_a_command(tmp_path):
    calls = []

    def run(*argv, limit=60):
        calls.append(argv)
        return 0, ""
    assert wifi.join("Home", wifi.WPA3, folder=str(tmp_path), run=run, key="s3cret-key")
    kept, = tmp_path.iterdir()
    assert kept.stat().st_mode & 0o777 == 0o600 and "psk=s3cret-key" in kept.read_text()
    assert not any("s3cret" in str(argv) for argv in calls)


def test_a_wifi_network_that_refuses_leaves_no_file(tmp_path):
    assert not wifi.join("Home", wifi.PERSONAL, folder=str(tmp_path), key="12345678",
                         run=lambda *argv, limit=60: (int("up" in argv), ""))
    assert not list(tmp_path.iterdir())


def talk(*said):
    """A screen whose boxes answer in this order; None is Back."""
    left, shown = list(said), []

    def run(argv, **more):
        shown.append(argv)
        if "--infobox" in argv or "--msgbox" in argv:
            return subprocess.CompletedProcess(argv, 0, stderr="")
        answer = left.pop(0)
        return subprocess.CompletedProcess(argv, 1 if answer is None else 0, stderr="" if answer is None else str(answer))
    return main.Screen(run=run), shown, left


def test_every_language_has_every_word_and_the_same_values():
    for lang, own in words.WORDS.items():
        assert len(words._TEXT[lang].replace("\n", "|").split("|")) == len(words.KEYS), lang
        assert {k for k, text in own.items() if "%1" in text} == {"password", "joining", "refused", "old"}, lang
    assert {row[1] for row in words.LANGUAGES} == set(words.WORDS)


def test_accessibility_is_large_at_once_and_asked_in_the_language(monkeypatch):
    done = []
    monkeypatch.setattr(main, "text_size", done.append)
    screen, shown, left = talk(len(words.LANGUAGES), 1, "0\n1\n")
    screen.lang, _, _, asked = main.language(screen)
    assert asked and done == [True]
    assert main.accessibility(screen) == ["large", "reader"] and not left
    assert words.say("fr", "reader") in shown[-1] and done == [True]


def test_without_accessibility_nothing_more_is_asked():
    assert main.language(talk(0)[0])[3] is False
    assert main.accessibility(talk(None)[0]) is None


def test_boxes_fit_the_screen_that_large_text_leaves(monkeypatch):
    monkeypatch.setattr(main.os, "get_terminal_size", lambda fd: os.terminal_size((50, 18)))
    monkeypatch.setattr(main.sys, "stdin", types.SimpleNamespace(fileno=lambda: 0))
    assert main.room(22, 76) == (17, 48) and main.room(8, 40) == (8, 40)


def test_the_package_is_told_what_is_needed(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "CHOICES", str(tmp_path / "choices"))
    main.leave("fr", "fr_FR.UTF-8", "fr", "", ["reader", "osk"])
    assert "access=reader,osk\n" in (tmp_path / "choices").read_text()


def test_every_keyboard_offered_first_exists():
    names, variants = main.layouts()
    for *_, first in words.LANGUAGES:
        for key in first:
            layout, _, variant = key.partition(":")
            assert layout in names and (not variant or variant in variants[layout]), key


def test_a_keyboard_that_is_not_offered_first_is_found_with_its_variant():
    names, variants = main.layouts()
    every = sorted(names, key=names.get)
    own = sorted(variants["cz"].items(), key=lambda pair: pair[1])
    at = [name for name, _ in own].index("qwerty")
    screen, _, left = talk(1, every.index("cz"), at + 1)
    assert main.keyboard(screen, ("us",)) == ("cz", "qwerty") and not left
    assert main.keyboard(talk(None)[0], ("us",)) is None


def test_a_hidden_company_network_is_asked_for_completely(monkeypatch):
    joined, up = [], iter([False, True])
    monkeypatch.setattr(main, "online", lambda: next(up))
    monkeypatch.setattr(wifi, "scan", lambda: [("Cafe", 50, wifi.OPEN)])
    monkeypatch.setattr(wifi, "join", lambda *a, **k: joined.append((a, k)) or True)
    screen, shown, left = talk(2, "Work", 2, 0, "me@work", "pass")
    assert main.network(screen) and not left
    assert joined == [(("Work", wifi.ENTERPRISE), {"hidden": True, "method": "peap", "user": "me@work", "key": "pass"})]
    assert not any("pass" == cell for argv in shown for cell in argv)


def mirrors(monkeypatch, tmp_path):
    file = tmp_path / "raye.list"
    file.write_text("# order\nhttps://one/\tpriority:1\nhttps://two/\tpriority:2\n")
    monkeypatch.setattr(main, "MIRRORS", str(file))
    return file


@pytest.mark.parametrize("said, word", [
    ("E: Failed to fetch x  Hash Sum mismatch", "changed"), ("E: The repository 'x' is not signed.", "changed"),
    ("E: Failed to fetch x  Could not resolve 'x'", "failed")])
def test_a_wrong_file_and_a_lost_line_are_told_apart(monkeypatch, tmp_path, said, word):
    mirrors(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "LOG", str(tmp_path / "log"))

    def run(argv, stdout, **more):
        stdout.write(said + "\n")
        stdout.flush()
        return subprocess.CompletedProcess(argv, 100)
    assert main.get(talk()[0], run) == word


def test_a_wrong_first_server_is_followed_by_the_next(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "LOG", str(tmp_path / "log"))
    file, asked = mirrors(monkeypatch, tmp_path), []

    def run(argv, stdout, **more):
        first = main.servers()[0]
        asked.append(first)
        stdout.write("x is not signed\n" * (first == "https://one/"))
        stdout.flush()
        return subprocess.CompletedProcess(argv, 100 if first == "https://one/" else 0)
    assert main.get(talk()[0], run) is None and asked == ["https://one/", "https://two/", "https://two/"]
    assert file.read_text() == "https://two/\tpriority:1\nhttps://one/\tpriority:2\n"


def test_the_package_is_only_installed_after_a_good_index(monkeypatch, tmp_path):
    mirrors(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "LOG", str(tmp_path / "log"))
    calls = []
    assert main.get(talk()[0], lambda argv, **more: calls.append(argv) or subprocess.CompletedProcess(argv, 0)) is None
    assert ["update" in calls[0], calls[1][-2:]] == [True, ["install", "raye-netinstall"]]
    assert not any("llow" in cell for argv in calls for cell in argv)


def test_firmware_keeps_the_two_newest_of_an_intel_family_and_drops_servers():
    have = {f"intel/iwlwifi/iwlwifi-bz-{n}.ucode" for n in (90, 91, 101)} | {"rtl_nic/a.fw", "rtl_nic/b.fw", "bnx2x/c.fw",
            "ath11k/WCN/board-2.bin"}
    assert firmware.picked({"rtl_nic/a.fw", "bnx2x/c.fw", "intel/iwlwifi/iwlwifi-bz-90.ucode"}, have) == {
        "intel/iwlwifi/iwlwifi-bz-91.ucode", "intel/iwlwifi/iwlwifi-bz-101.ucode", "rtl_nic/a.fw", "ath11k/WCN/board-2.bin"}
