import configparser
import os
import pathlib
import subprocess

import pytest

TOP = pathlib.Path(__file__).resolve().parents[1]
GNOME = TOP / "gnome"
DEBIAN = TOP / "debian"


def ini(name):
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read_string((GNOME / name).read_text())
    return parser


def depends():
    block = (DEBIAN / "control").read_text().split("Package: raye-gnome")[1]
    return block.split("Depends:")[1].split("\n# ")[0]


def test_lock_daemon_can_draw_no_screen():
    unit = ini("raye-gnome-lock.service")
    source, target = unit["Service"]["BindReadOnlyPaths"].split(":")
    assert target == "/run/systemd/seats"
    assert f"gnome/seat0 {source.lstrip('/')}" in (DEBIAN / "raye-gnome.install").read_text()
    assert "CAN_GRAPHICAL=0" in (GNOME / "seat0").read_text().split()
    assert "Install" not in unit


def test_lock_daemon_starts_only_when_asked():
    bus = ini("org.gnome.DisplayManager.service")["D-BUS Service"]
    assert bus["Name"] == ini("raye-gnome-lock.service")["Service"]["BusName"]
    assert bus["SystemdService"] == "raye-gnome-lock.service"


def test_software_updates_opens_raye_update(tmp_path):
    stub = tmp_path / "raye-settings"
    stub.write_text('#!/bin/sh\necho "$@"\n')
    stub.chmod(0o755)
    out = subprocess.run([str(GNOME / "update-manager")], capture_output=True, text=True, check=True,
                         env={"PATH": f"{tmp_path}:/usr/bin:/bin"})
    assert out.stdout == "--page update\n"


def test_no_second_update_tool_and_no_keyboard_change():
    control = (DEBIAN / "control").read_text()
    assert "Conflicts: im-config, update-manager" in control
    for name in ("gnome-software", "update-notifier", "ubuntu-session", "update-manager"):
        assert name not in depends()


def test_what_is_moved_aside_is_put_back():
    pre = (DEBIAN / "raye-gnome.preinst").read_text()
    post = (DEBIAN / "raye-gnome.postrm").read_text()
    for path in ("/usr/share/pixmaps/ubuntu-logo-text.svg", "/usr/share/pixmaps/ubuntu-logo-text-dark.svg",
                 "/usr/share/dbus-1/services/org.freedesktop.FileManager1.service"):
        assert path in pre and path in post


def run_postinst(root, link_to):
    (root / "usr/bin").mkdir(parents=True)
    sddm = root / "usr/bin/sddm"
    sddm.write_text("")
    sddm.chmod(0o755)
    link = root / "etc/systemd/system/display-manager.service"
    link.parent.mkdir(parents=True)
    if link_to:
        link.symlink_to(link_to)
    subprocess.run(["sh", str(DEBIAN / "raye-gnome.postinst"), "configure"], check=True,
                   env={**os.environ, "RAYE_ROOT": str(root)})
    return os.readlink(link)


@pytest.mark.parametrize("before", [None, "/usr/lib/systemd/system/gdm.service", "/lib/systemd/system/gdm3.service"])
def test_sddm_stays_the_sign_in_screen(tmp_path, before):
    assert run_postinst(tmp_path, before).endswith("/sddm.service")


def test_another_choice_of_the_person_stays(tmp_path):
    other = "/usr/lib/systemd/system/lightdm.service"
    assert run_postinst(tmp_path, other) == other


def test_the_lock_daemon_is_started_before_gnome_shell():
    # GNOME Shell asks once whether it can lock; a daemon started by that question answers too late
    unit = (TOP / "gnome/raye-gnome-lock-first.service").read_text()
    drop_in = (TOP / "gnome/lock-first.conf").read_text()
    assert "Type=oneshot" in unit and "StartServiceByName su org.gnome.DisplayManager 0" in unit
    assert "RemainAfterExit" not in unit  # again at every sign-in
    assert "sleep" not in unit
    assert "Wants=raye-gnome-lock-first.service" in drop_in
    assert "After=raye-gnome-lock-first.service" in drop_in
    install = (TOP / "debian/raye-gnome.install").read_text()
    assert "usr/lib/systemd/user/org.gnome.Shell@.service.d" in install


def test_gnome_keeps_its_own_portals():
    # Raye's /etc/xdg portals.conf is read before anything in /usr/share; only a
    # desktop file in the same folder beats it, and GNOME gets KDE's dialogs without
    conf = ini("gnome-portals.conf")["preferred"]
    assert conf["default"] == "gnome;gtk;"
    assert conf["org.freedesktop.impl.portal.Secret"] == "gnome-keyring;"
    assert "kde" not in str(dict(conf))
    install = (TOP / "debian/raye-gnome.install").read_text()
    assert "gnome/gnome-portals.conf etc/xdg/xdg-desktop-portal" in install
