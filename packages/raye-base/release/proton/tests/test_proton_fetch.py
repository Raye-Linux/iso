"""raye-proton-fetch: Raye Proton comes by itself once a game launcher that
uses it is there, once, and never against the person's choice."""
import os
import pathlib
import re
import subprocess

import pytest

HERE = pathlib.Path(__file__).resolve().parent.parent
BASE = HERE.parent.parent
FETCH = HERE / "raye-proton-fetch"
CONTROL = (BASE / "debian/control").read_text()
TOOL = "usr/share/steam/compatibilitytools.d/raye-proton/version"


@pytest.fixture
def pc(tmp_path):
    root, bin_, log = tmp_path / "root", tmp_path / "bin", tmp_path / "log"
    root.mkdir()
    bin_.mkdir()
    (bin_ / "apt-get").write_text(
        '#!/bin/sh\necho "apt-get $*" >> "$LOG"\n'
        'case "$*" in *install*) [ -z "$APT_FAIL" ] || exit 100\n'
        ' mkdir -p "$RAYE_ROOT/%s"; echo 1 > "$RAYE_ROOT/%s";; esac\n' % (os.path.dirname(TOOL), TOOL))
    (bin_ / "apt-cache").write_text(
        '#!/bin/sh\n[ -n "$NO_LISTS" ] || printf "raye-proton:\\n  Candidate: 1\\n"\n')
    (bin_ / "systemctl").write_text('#!/bin/sh\necho "systemctl $*" >> "$LOG"\n')
    for f in bin_.iterdir():
        f.chmod(0o755)

    def run(*args, **env):
        r = subprocess.run(["sh", str(FETCH), *args], capture_output=True, text=True,
                           env={"PATH": f"{bin_}:/usr/bin:/bin", "RAYE_ROOT": str(root), "LOG": str(log), **env})
        return r.returncode, log.read_text() if log.exists() else ""

    def add(path):
        p = root / path
        p.mkdir(parents=True, exist_ok=True)

    return type("Pc", (), {"run": staticmethod(run), "add": staticmethod(add), "root": root})


LAUNCHERS = ["var/lib/flatpak/app/com.valvesoftware.Steam",
             "home/ana/.local/share/flatpak/app/com.valvesoftware.Steam",
             "usr/games/steam", "usr/bin/steam", "usr/games/lutris", "usr/bin/lutris", "opt/Heroic"]


def test_nothing_to_do_without_a_launcher(pc):
    assert pc.run("--needed")[0] == 1
    assert pc.run() == (0, "")


@pytest.mark.parametrize("path", LAUNCHERS)
def test_each_launcher_brings_it(pc, path):
    pc.add(path)
    assert pc.run("--needed")[0] == 0
    code, log = pc.run()
    assert code == 0 and "install" in log and "raye-proton" in log
    assert (pc.root / TOOL).exists()
    assert pc.run("--needed")[0] == 1


def test_a_pc_that_has_it_downloads_nothing(pc):
    pc.add(LAUNCHERS[0])
    pc.add(os.path.dirname(TOOL))
    (pc.root / TOOL).write_text("1")
    assert pc.run("--needed")[0] == 1
    assert pc.run() == (0, "")


def test_removing_it_later_is_final(pc):
    pc.add(LAUNCHERS[0])
    pc.run()
    (pc.root / TOOL).unlink()
    assert pc.run("--needed")[0] == 1


def test_a_failed_download_is_tried_again(pc):
    pc.add(LAUNCHERS[0])
    assert pc.run(APT_FAIL="1")[0] == 75
    assert pc.run("--needed")[0] == 0
    assert pc.run()[0] == 0


def test_a_new_install_without_package_lists_reads_them_first(pc):
    pc.add(LAUNCHERS[0])
    _, log = pc.run(NO_LISTS="1")
    lines = log.splitlines()
    assert "update" in lines[0] and "install" in lines[1]


def test_it_never_removes_a_package_and_waits_for_apt(pc):
    pc.add(LAUNCHERS[0])
    _, log = pc.run()
    line = next(l for l in log.splitlines() if "install" in l)
    assert "--no-remove" in line and "DPkg::Lock::Timeout" in line
    assert "Keep-Downloaded-Packages=false" in line


def test_the_signed_in_person_gets_it_at_once(pc):
    pc.add(LAUNCHERS[0])
    pc.add("run/user/1000")
    pc.add("run/user/120")
    _, log = pc.run()
    assert "--machine=1000@.host" in log and "raye-proton-setup.service" in log
    assert "raye-proton-default.path" in log
    assert "120@" not in log


def depends(package):
    block = re.search(r"^Package: %s\n(.*?)(?:\n\n|\Z)" % package, CONTROL, re.S | re.M)
    assert block, package
    return re.sub(r"\s+", " ", block[1])


def test_pcs_that_have_raye_proton_keep_it():
    # an or-dependency still counts as needed: autoremove leaves it alone
    assert "raye-proton | raye-proton-on-demand" in depends("raye-gaming")


def test_the_units_are_shipped():
    paths = (BASE / "debian/raye-release-paths").read_text()
    for name in ("raye-proton-fetch", "raye-proton-fetch.service", "raye-proton-fetch.timer", "raye-proton-fetch.path"):
        assert re.search(r"^raye-proton-on-demand\s+release/proton/%s\s" % re.escape(name), paths, re.M), name
