import configparser
import os
import pathlib
import re
import subprocess
from pathlib import Path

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
    assert bus["Name"] == "org.gnome.DisplayManager"
    assert bus["SystemdService"] == "raye-gnome-lock.service"
    # a second unit with gdm.service's bus name breaks gdm3's own service
    assert "BusName" not in ini("raye-gnome-lock.service")["Service"]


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


KDE_CSS = "@import 'colors.css';\n@import 'window_decorations.css';\n"


def session(tmp_path, gtk_css, gnome="exit 0", restore_only=False):
    """Run the session wrapper with stand-ins; return (config folder, what GNOME saw)."""
    conf = tmp_path / "config"
    for v in ("gtk-3.0", "gtk-4.0"):
        (conf / v).mkdir(parents=True, exist_ok=True)
        if gtk_css is not None:
            (conf / v / "gtk.css").write_text(gtk_css)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name in ("dbus-update-activation-environment", "systemctl", "gnome-keyring-daemon"):
        (bin_dir / name).write_text('#!/bin/sh\necho "$0 $*" >> "%s"\n' % (tmp_path / "calls"))
        (bin_dir / name).chmod(0o755)
    seen = tmp_path / "seen"
    fake = bin_dir / "gnome-session"
    fake.write_text('#!/bin/sh\n{ echo "profile=$DCONF_PROFILE"; ls "%s/gtk-4.0"; } > "%s"\n%s\n' % (conf, seen, gnome))
    fake.chmod(0o755)
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(conf), "PATH": "%s:/usr/bin:/bin" % bin_dir}
    args = ["sh", str(GNOME / "session")] + (["restore"] if restore_only else [])
    subprocess.run(args, env=env, check=False, timeout=20)
    return conf, seen.read_text() if seen.exists() else ""


def test_gnome_has_its_own_settings_store_and_not_plasmas_css(tmp_path):
    conf, seen = session(tmp_path, KDE_CSS)
    assert "profile=raye-gnome" in seen
    assert "gtk.css\n" not in seen  # set aside while GNOME runs
    assert (conf / "gtk-4.0/gtk.css").read_text() == KDE_CSS  # back afterwards
    assert (conf / "gtk-3.0/gtk.css").read_text() == KDE_CSS
    # never left empty, never a profile that does not exist (dconf would then keep nothing)
    back = "user" if Path("/etc/dconf/profile/user").exists() else "raye-default"
    assert "DCONF_PROFILE=" + back in (tmp_path / "calls").read_text()
    assert "raye-default" in (TOP / "debian/rules").read_text()


def test_the_persons_own_css_is_not_touched(tmp_path):
    own = "@import 'colors.css';\nwindow { border-radius: 0; }\n"
    conf, seen = session(tmp_path, own)
    assert "gtk.css\n" in seen
    assert (conf / "gtk-4.0/gtk.css").read_text() == own


def test_css_comes_back_after_a_crash_of_gnome(tmp_path):
    conf, _ = session(tmp_path, KDE_CSS, gnome="kill -SEGV $$")
    assert (conf / "gtk-4.0/gtk.css").read_text() == KDE_CSS


def test_css_comes_back_after_a_power_cut(tmp_path):
    conf, _ = session(tmp_path, None)
    (conf / "gtk-4.0/gtk.css.raye-kde").write_text(KDE_CSS)  # left by a session that never ended
    session(tmp_path, None, restore_only=True)
    assert (conf / "gtk-4.0/gtk.css").read_text() == KDE_CSS
    assert not (conf / "gtk-4.0/gtk.css.raye-kde").exists()


def test_a_newer_css_is_never_overwritten_by_the_saved_one(tmp_path):
    conf, _ = session(tmp_path, None)
    (conf / "gtk-4.0/gtk.css.raye-kde").write_text(KDE_CSS)
    (conf / "gtk-4.0/gtk.css").write_text("window {}\n")
    session(tmp_path, None, restore_only=True)
    assert (conf / "gtk-4.0/gtk.css").read_text() == "window {}\n"
    assert (conf / "gtk-4.0/gtk.css.raye-kde").exists()  # nothing deleted


def test_the_session_entry_and_the_two_safety_nets_are_installed():
    install = (TOP / "debian/raye-gnome.install").read_text()
    assert "gnome/session usr/libexec/raye-gnome" in install
    assert "gnome/dconf-profile" in (TOP / "debian/rules").read_text() + install
    assert "Exec=/usr/libexec/raye-gnome/session" in (GNOME / "gnome.desktop").read_text()
    assert "raye-gnome-restore.service" in install and "plasma-workspace/env" in install
    assert "gnome.desktop" in (TOP / "debian/raye-gnome.preinst").read_text()
    assert "gnome.desktop" in (TOP / "debian/raye-gnome.postrm").read_text()


def test_gnomes_keyring_stays_in_gnome(tmp_path):
    drop = (GNOME / "keyring-only-in-gnome.conf").read_text()
    assert "ConditionEnvironment=XDG_CURRENT_DESKTOP=GNOME" in drop
    rules = (TOP / "debian/rules").read_text()
    for unit in ("gnome-keyring-daemon.service", "gnome-keyring-daemon.socket",
                 "gcr-ssh-agent.service", "gcr-ssh-agent.socket"):
        assert unit in rules
    preinst = (TOP / "debian/raye-gnome.preinst").read_text()
    postrm = (TOP / "debian/raye-gnome.postrm").read_text()
    for name in ("org.freedesktop.secrets.service", "org.gnome.keyring.service"):
        assert name in preinst and name in postrm
    session(tmp_path, None)
    calls = (tmp_path / "calls").read_text()
    assert "start gcr-ssh-agent.socket" in calls
    assert "stop gcr-ssh-agent.socket" in calls
    assert "unset-environment DCONF_PROFILE XDG_CURRENT_DESKTOP" in calls


def test_the_keyring_opened_at_sign_in_is_the_one_gnome_uses(tmp_path):
    # a second daemon from systemd would take the socket and have no password
    session(tmp_path, None)
    calls = (tmp_path / "calls").read_text().splitlines()

    def line(end):
        return next(i for i, c in enumerate(calls) if c.endswith(end))

    units = "gnome-keyring-daemon.socket gnome-keyring-daemon.service"
    start = line("gnome-keyring-daemon --start --components=pkcs11,secrets")
    assert line("mask --runtime " + units) < line("XDG_CURRENT_DESKTOP=GNOME") < start
    assert line("unmask --runtime " + units) > start
    assert not any(" start " in c and "gnome-keyring-daemon." in c for c in calls)


def test_the_settings_store_has_a_name_dconf_can_write():
    # the name becomes a D-Bus object path: with a hyphen, nothing was ever saved
    for name in ("dconf-profile", "dconf-profile-default"):
        for line in (GNOME / name).read_text().split():
            assert re.fullmatch(r"(user|system)-db:[A-Za-z0-9_]+", line), line


def test_automatic_sign_in_leaves_gnome_when_it_is_removed():
    post = (DEBIAN / "raye-gnome.postrm").read_text()
    assert "Session=plasma.desktop" in post


def test_the_idle_keyring_daemon_ends_in_plasma(tmp_path):
    # left running, it made a password change miss GNOME's safe
    stub = tmp_path / "pkill"
    stub.write_text('#!/bin/sh\nprintf "%%s\\n" "$@" > "%s"\n' % (tmp_path / "args"))
    stub.chmod(0o755)
    subprocess.run(["sh", "-c", ". ./gnome/raye-gnome-plasma-env.sh"], check=True,
                   cwd=TOP, env={"PATH": "%s:/usr/bin:/bin" % tmp_path})
    args = (tmp_path / "args").read_text().splitlines()
    assert args[:2] == ["-u", str(os.getuid())] and args[2] == "-f"
    pattern = re.compile(args[3])
    assert pattern.search("/usr/bin/gnome-keyring-daemon --daemonize --login")
    for gnomes in ("/usr/bin/gnome-keyring-daemon --start --components=pkcs11,secrets",
                   "/usr/bin/gnome-keyring-daemon --foreground --components=pkcs11,secrets"):
        assert not pattern.search(gnomes)
