"""The session does not wait for the energy service, and the portal helpers start side by side."""
import configparser
import pathlib

USER = pathlib.Path(__file__).resolve().parents[1] / "user"
PATHS = USER.parents[2] / "debian" / "raye-release-paths"
ENERGY = "plasma-powerdevil.service.d/raye-session-start.conf"
PORTALS = "plasma-plasmashell.service.d/raye-portals.conf"


def unit(name):
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read_string((USER / name).read_text())
    assert parser.sections() == ["Unit"], "only the order changes, not the service"
    return dict(parser["Unit"])


def test_session_does_not_wait_for_the_energy_service():
    assert unit(ENERGY)["DefaultDependencies"] == "no"


def test_energy_service_keeps_what_the_default_gave_it():
    settings = unit(ENERGY)
    assert settings["Requires"] == settings["After"] == "basic.target"
    assert settings["Conflicts"] == settings["Before"] == "shutdown.target"


def test_portal_helpers_are_wanted_and_never_required():
    settings = unit(PORTALS)
    assert list(settings) == ["Wants"], "a missing helper must not stop the desktop"
    assert set(settings["Wants"].split()) == {
        "xdg-desktop-portal-gtk.service",
        "plasma-xdg-desktop-portal-kde.service",
        "raye-files-portal.service",
    }


def test_both_are_installed():
    rows = [line.split() for line in PATHS.read_text().splitlines()]
    for name in (ENERGY, PORTALS):
        assert ["raye-desktop", f"release/tuning/user/{name}", f"usr/lib/systemd/user/{name}"] in rows
