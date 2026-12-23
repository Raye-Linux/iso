"""raye-screen-check: what it says from what KWin and the driver answer."""

import importlib.machinery
import importlib.util
import pathlib

TOOL = pathlib.Path(__file__).resolve().parent.parent / "raye-screen-check"
loader = importlib.machinery.SourceFileLoader("screen_check", str(TOOL))
check = importlib.util.module_from_spec(importlib.util.spec_from_loader("screen_check", loader))
loader.exec_module(check)

SUPPORT = """Screens
Screen 0:
Name: DP-1
Refresh Rate: 164999
Adaptive Sync: automatic
Screen 1:
Name: HDMI-A-1
Adaptive Sync: incapable
"""


def test_each_screen_gets_one_plain_line():
    found = check.screens(SUPPORT)
    assert found == [("DP-1", "automatic"), ("HDMI-A-1", "incapable")]
    assert check.screen_line(*found[0]) == "Screen DP-1: variable refresh rate ON for full-screen games"
    assert "no variable refresh rate" in check.screen_line(*found[1])


def test_tearing_is_never_claimed_when_the_driver_was_not_asked():
    assert "could not be asked" in check.tearing_line(None, True)
    assert "not possible" in check.tearing_line(False, True)
    assert check.tearing_line(True, False).endswith("possible, OFF")


def test_the_reply_of_busctl_is_read_and_junk_is_empty():
    assert check.reply_text('{"type":"s","data":["Name: DP-1\\nAdaptive Sync: never\\n"]}').startswith("Name: DP-1\n")
    assert check.reply_text("Failed to connect") == ""
