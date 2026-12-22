"""Raye Proton is its own package now (packages/raye-proton: GE-Proton
built by Raye, with Steam's bridge); raye-gaming brings it and no longer
ships the first Raye Proton, a launcher on raye-wine."""
import pathlib
import re

import pytest

BASE = pathlib.Path(__file__).resolve().parents[3]


def gaming_stanza():
    control = (BASE / "debian/control").read_text()
    return re.search(r"^Package: raye-gaming\n(.*?)(?=^Package: )", control, re.S | re.M).group(1)


def test_raye_gaming_brings_raye_proton():
    depends = re.search(r"^Depends:(.*?)(?=^\S)", gaming_stanza(), re.S | re.M).group(1)
    assert re.search(r"(^|[\s,])raye-proton \| raye-proton-on-demand\s*,", depends)


def test_raye_gaming_no_longer_ships_the_launcher():
    paths = (BASE / "debian/raye-release-paths").read_text()
    lines = [l for l in paths.splitlines() if l.startswith("raye-gaming ")]
    assert not [l for l in lines if "compatibilitytools.d/raye-proton" in l or "raye-proton-setup" in l]
    assert not (BASE / "release/proton/proton").exists()


def test_raye_proton_takes_over_the_launcher_s_files():
    # raye-base is built alone (the image copies one package per build dir):
    # the sibling package is only there in the full source tree, where
    # tests/test_proton_in_image.sh and this test run together.
    sibling = BASE.parent / "raye-proton/debian/control"
    if not sibling.exists():
        pytest.skip("packages/raye-proton is not beside raye-base in this build tree")
    control = sibling.read_text()
    assert "\nReplaces: raye-gaming\n" in control and "Breaks:" not in control
