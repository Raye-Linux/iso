import pathlib
import sys

import pytest

PACKAGE = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(PACKAGE / "debian"))
import lists  # noqa: E402


def test_the_list_is_the_normal_one_without_the_live_parts():
    text = "# x\nraye-desktop\ncasper\ncurl # tool\n"
    assert lists.full(text, ["casper"]) == ["raye-desktop", "curl", lists.KERNEL]
    assert lists.full("raye-desktop\nlinux-image-x\n", []) == ["raye-desktop", "linux-image-x"]


def test_what_the_live_packages_bring_is_named_once():
    assert lists.full("raye-desktop\ncurl\n", [], "# why\ncurl\neject\n") == ["raye-desktop", "curl", "eject", lists.KERNEL]


def test_a_build_without_locales_is_noticed():
    with pytest.raises(SystemExit):
        lists.locales("nothing")
