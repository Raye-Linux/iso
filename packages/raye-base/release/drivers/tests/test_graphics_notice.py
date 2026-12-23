# SPDX-License-Identifier: GPL-3.0-or-later
"""The person is told when the NVIDIA card has no driver of its own, with
one button: raye-drivers writes why, raye-hw-notice says it."""
import pathlib
import re

import pytest

from test_hw_notice import HERE, hw, pci  # noqa: F401  (hw is a fixture)

BOOT = pathlib.Path("/proc/sys/kernel/random/boot_id")


@pytest.fixture()
def pc(hw, tmp_path, monkeypatch):  # noqa: F811
    """A PC with an RTX 5060 shown by the basic driver, and what it says."""
    dev = pci(tmp_path / "sys", "0000:01:00.0", "0x030000", driver="nouveau", child="drm/card0", vendor="0x10de")
    (dev / "modalias").write_text("pci:v000010DEd00002D05sv00001043sd00008A00bc03sc00i00\n")
    monkeypatch.setattr(hw, "SYS", tmp_path / "sys")
    monkeypatch.setattr(hw, "PROBLEM", tmp_path / "drivers-problem")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(hw, "name", lambda dev: "NVIDIA GeForce RTX 5060")
    monkeypatch.setattr(hw.time, "sleep", lambda s: None)
    hw.said = []
    monkeypatch.setattr(hw, "ask", lambda *a: hw.said.append(a))
    hw.restarts = []
    monkeypatch.setattr(hw, "restart_notice", lambda: hw.restarts.append(1))

    def problem(reason, boot=None):
        (tmp_path / "drivers-problem").write_text(f"{reason}\n{boot or BOOT.read_text().strip()}\n")
    hw.problem = problem
    hw.root = tmp_path
    return hw


@pytest.mark.parametrize("reason, page, words", [
    ("offline", "network", "internet"),
    ("missing", "update/drivers", "yet"),
    ("failed", "update/drivers", "next start"),
    ("old", "update/drivers", "no longer")])
def test_says_why_and_what_to_do_with_one_button(pc, reason, page, words):
    pc.problem(reason)
    pc.look_graphics(pc.WORDS["en"], settled=True)
    [(title, body, button, command)] = pc.said
    assert "RTX 5060" in body and words in body
    assert command == ["raye-settings", "--page", page]
    assert re.search(r"RAYE-GPU-0\d", body)
    # never a command to type, never a raw error
    assert not re.search(r"sudo|apt|Terminal|exit", title + body)


def test_a_card_with_the_basic_driver_is_not_silent(pc):
    # nouveau gives the card a screen, so it did not count as broken
    assert pc.broken(pc.SYS) == []
    pc.problem("missing")
    pc.look(pc.WORDS["en"])
    assert len(pc.said) == 1


def test_said_once_and_again_when_the_reason_changes(pc):
    for reason in ("missing", "missing", "failed", "failed"):
        pc.problem(reason)
        pc.look_graphics(pc.WORDS["en"], settled=True)
    assert len(pc.said) == 2


def test_no_network_waits_until_the_person_had_time_to_choose_one(pc):
    pc.problem("offline")
    pc.look_graphics(pc.WORDS["en"], settled=False)
    assert pc.said == []
    pc.look_graphics(pc.WORDS["en"], settled=True)
    assert len(pc.said) == 1


def test_a_restart_is_asked_only_in_the_start_the_driver_came_in(pc):
    pc.problem("restart")
    pc.look_graphics(pc.WORDS["en"], settled=False)
    assert (pc.restarts, pc.said) == ([1], [])
    pc.look_graphics(pc.WORDS["en"], settled=True)
    pc.problem("restart", boot="another-start")
    pc.look_graphics(pc.WORDS["en"], settled=True)
    assert pc.restarts == [1]


def test_once_it_works_the_next_time_is_said_again(pc):
    pc.problem("restart")
    pc.look_graphics(pc.WORDS["en"], settled=False)
    (pc.SYS / "module/nvidia").mkdir(parents=True)
    pc.PROBLEM.unlink()
    pc.look_graphics(pc.WORDS["en"], settled=True)
    pc.problem("restart")
    pc.look_graphics(pc.WORDS["en"], settled=False)
    assert pc.restarts == [1, 1]


def test_no_network_is_not_said_again_at_the_next_start(pc):
    for _ in range(2):
        pc.problem("offline")
        pc.look_graphics(pc.WORDS["en"], settled=False)
        pc.look_graphics(pc.WORDS["en"], settled=True)
    assert len(pc.said) == 1


@pytest.mark.parametrize("text", ["", "\n", "something else\nx\n"])
def test_nothing_or_something_odd_says_nothing(pc, text):
    pc.PROBLEM.write_text(text)
    pc.look_graphics(pc.WORDS["en"], settled=True)
    pc.PROBLEM.unlink()
    pc.look_graphics(pc.WORDS["en"], settled=True)
    assert pc.said == []


def test_a_running_nvidia_driver_or_a_card_taken_out_says_nothing(pc):
    pc.problem("failed")
    (pc.SYS / "module/nvidia").mkdir(parents=True)
    pc.look_graphics(pc.WORDS["en"], settled=True)
    (pc.SYS / "module/nvidia").rmdir()
    (pc.SYS / "bus/pci/devices/0000:01:00.0").unlink()
    pc.look_graphics(pc.WORDS["en"], settled=True)
    assert pc.said == []


def test_one_message_for_a_card_without_any_picture_driver(pc):
    dev = (pc.SYS / "bus/pci/devices/0000:01:00.0").resolve()
    (dev / "drm/card0").rmdir()
    assert [d.kind for d in pc.broken(pc.SYS)] == ["graphics"]
    shown = []
    pc.show = lambda *a: shown.append(a)
    pc.problem("missing")
    pc.look(pc.WORDS["en"])
    assert len(pc.said) == 1 and shown == []


def test_shown_when_it_happens_with_nothing_running_in_between():
    paths = (HERE.parent.parent / "debian/raye-release-paths").read_text()
    for unit in ("raye-graphics-notice.path", "raye-graphics-notice.service"):
        assert f"usr/lib/systemd/user/{unit}" in paths
    watch = (HERE / "raye-graphics-notice.path").read_text()
    assert "PathChanged=/var/lib/raye/drivers-problem" in watch
    assert "ConditionKernelCommandLine=!boot=casper" in watch
    assert "ExecStart=/usr/libexec/raye-hw-notice --graphics" in (HERE / "raye-graphics-notice.service").read_text()
