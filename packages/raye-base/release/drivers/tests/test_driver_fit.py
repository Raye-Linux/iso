# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-driver-fit: the NVIDIA driver version that goes with the kernel
modules Raye signed, when Ubuntu already has a newer driver than they fit."""
import subprocess
from pathlib import Path

import pytest

DRIVERS = Path(__file__).resolve().parents[1]
DRIVER = "nvidia-driver-595-open"
MODULES = "linux-modules-nvidia-595-open-raye"
OLD = "595.112.07-0ubuntu0.26.04.1"
NEW = "595.112.13-0ubuntu0.26.04.1"

PLAN = f"""NOTE: This is only a simulation!
Inst nvidia-kernel-common-595 ({OLD} Ubuntu:26.04/resolute-security [amd64])
Inst libnvidia-gl-595:i386 ({OLD} Ubuntu:26.04/resolute-security [i386])
Inst nvidia-prime [0.8.16] (0.8.17.2build1 Ubuntu:26.04/resolute [all]) []
Inst {DRIVER} ({OLD} Ubuntu:26.04/resolute-security [amd64])
Conf {DRIVER} ({OLD} Ubuntu:26.04/resolute-security [amd64])
"""


class Apt:
    """apt with these versions of the driver (newest first) and one of the modules."""

    def __init__(self, tmp, drivers=(NEW, OLD), modules="7.3.8+raye1+nv595.112.07", plan=PLAN):
        self.tmp, self.bin = tmp, tmp / "bin"
        self.bin.mkdir()
        self.preferences = tmp / "preferences"
        madison = "".join(f" {DRIVER} | {v} | http://archive.ubuntu.com/ubuntu resolute/restricted amd64 Packages\n"
                          for v in drivers)
        (tmp / "madison").write_text(madison)
        (tmp / "plan").write_text(plan or "")

        def policy(version):
            return f"echo '  Installed: (none)'; echo '  Candidate: {version}'"
        self.stub("apt-cache", f"""case "$1 $2" in
"policy {DRIVER}") {policy(drivers[0] if drivers else "(none)")} ;;
"policy {MODULES}") {policy(modules) if modules else ":"} ;;
"madison {DRIVER}") cat {tmp}/madison ;;
"show {DRIVER}="*) echo "Package: {DRIVER}"; echo "Source: nvidia-graphics-drivers-595" ;;
esac
""")
        self.stub("apt-get", f"""echo "$*" >>{tmp}/log
for a in "$@"; do case $a in Dir::Etc::preferences=*) cat "${{a#*=}}" >{tmp}/used ;; esac; done
{f"cat {tmp}/plan" if plan else "exit 100"}
""")

    def stub(self, name, text):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + text)
        path.chmod(0o755)

    def run(self, *args):
        return subprocess.run(["sh", str(DRIVERS / "raye-driver-fit"), *args], capture_output=True, text=True,
                              env={"PATH": f"{self.bin}:/usr/bin:/bin", "TMPDIR": str(self.tmp),
                                   "RAYE_APT_PREFERENCES": str(self.preferences)})


def test_ubuntu_is_ahead_so_the_driver_that_fits_is_chosen(tmp_path):
    done = Apt(tmp_path).run("pin", DRIVER, MODULES)
    assert done.returncode == 0
    assert f"Package: src:nvidia-graphics-drivers-595\nPin: version {OLD}\nPin-Priority: 1001\n" in done.stdout


def test_the_package_that_builds_modules_is_never_chosen(tmp_path):
    for i, drivers in enumerate([(NEW, OLD), (OLD,)]):
        (tmp_path / str(i)).mkdir()
        done = Apt(tmp_path / str(i), drivers=drivers).run("pin", DRIVER, MODULES)
        assert "Package: nvidia-dkms-595-open\nPin: version *\nPin-Priority: -1\n" in done.stdout


def test_the_newest_driver_fits_so_no_version_is_forced(tmp_path):
    done = Apt(tmp_path, drivers=(NEW, OLD), modules="7.3.8+raye2+nv595.112.13").run("pin", DRIVER, MODULES)
    assert done.returncode == 0 and "src:" not in done.stdout


def test_a_longer_version_with_the_same_start_does_not_fit(tmp_path):
    done = Apt(tmp_path, drivers=("595.112.070-0ubuntu1",)).run("pin", DRIVER, MODULES)
    assert done.returncode == 3 and done.stdout == ""


def test_ubuntus_own_modules_need_no_choice(tmp_path):
    done = Apt(tmp_path, modules="7.0.0-44.44+1").run("pin", DRIVER, MODULES)
    assert done.returncode == 0 and done.stdout == ""


@pytest.mark.parametrize("what", ["pin", "packages"])
@pytest.mark.parametrize("lists", [dict(drivers=(NEW,)), dict(drivers=()), dict(modules=None)])
def test_nothing_fits(tmp_path, what, lists):
    done = Apt(tmp_path, **lists).run(what, DRIVER, MODULES)
    assert done.returncode == 3 and done.stdout == ""
    assert "in the lists" in done.stderr


def test_the_packages_of_an_install(tmp_path):
    apt = Apt(tmp_path)
    done = apt.run("packages", DRIVER, MODULES, "nvidia-prime")
    assert done.returncode == 0
    assert done.stdout.splitlines() == [f"nvidia-kernel-common-595;{OLD};amd64", f"libnvidia-gl-595;{OLD};i386",
                                        "nvidia-prime;0.8.17.2build1;all", f"{DRIVER};{OLD};amd64"]
    [asked] = (tmp_path / "log").read_text().splitlines()
    assert asked.startswith("-s ") and f"install {DRIVER} {MODULES} -o Dir::Etc::preferences=" in asked
    assert f"Pin: version {OLD}" in (tmp_path / "used").read_text()
    # nothing is left behind
    assert not list(tmp_path.glob("tmp.*"))


def test_apt_cannot_install_them(tmp_path):
    done = Apt(tmp_path, plan=None).run("packages", DRIVER, MODULES)
    assert done.returncode == 4 and done.stdout == ""


def test_the_persons_own_choices_stay(tmp_path):
    apt = Apt(tmp_path)
    apt.preferences.write_text("Package: firefox\nPin: version 1*\nPin-Priority: 900\n")
    done = apt.run("pin", DRIVER, MODULES)
    assert done.stdout.startswith("Package: firefox\nPin: version 1*\nPin-Priority: 900\n\nPackage: ")


@pytest.mark.parametrize("args", [(), ("pin",), ("pin", DRIVER), ("other", DRIVER, MODULES), ("pin", "-o", MODULES),
                                  ("pin", "a;b", MODULES), ("packages", DRIVER, MODULES, "--allow-downgrades"),
                                  ("pin", "", MODULES)])
def test_only_package_names_are_taken(tmp_path, args):
    apt = Apt(tmp_path)
    done = apt.run(*args)
    assert done.returncode == 2 and not (tmp_path / "log").exists()
