# SPDX-License-Identifier: GPL-3.0-or-later
"""Which NVIDIA driver a card gets, and what happens when none can go in.

cards/*.txt is what Ubuntu's own tool (ubuntu-drivers-common
0.10.9ubuntu0.2) printed for these cards on 2026-12-23 with resolute's
package lists. Its closed packages (580, 595) list the RTX 5060 too, and
NVIDIA says they cannot drive it."""
from pathlib import Path

import pytest

from test_drivers import LIST, PC, RAYE

HERE = Path(__file__).resolve().parent
RTX5060, GTX1060, RTX3090 = ("0x10de", "0x2d05"), ("0x10de", "0x1c03"), ("0x10de", "0x2204")
GT730, INTEL = ("0x10de", "0x1287"), ("0x8086", "0x5917")
UBUNTU = "7.0.0-56-generic"


class Shop(PC):
    """A PC whose archive has these module packages for the Raye kernel."""

    def __init__(self, tmp, name, cards, raye=(), online=True, lists=True, **kw):
        super().__init__(tmp, cards=cards, **kw)
        self.recorded = (HERE / "cards" / f"{name}.txt").read_text() if name else ""
        self.raye = raye
        self.go(online, lists)

    def go(self, online=True, lists=True):
        log = f'echo "$(basename "$0") $*" >> {self.log}\n'
        self.stub("getent", "#!/bin/sh\n" + log + f"exit {0 if online else 2}\n")
        # the lists only come with "apt-get update": without them
        # ubuntu-drivers prints nothing at all
        have = self.tmp / "lists"
        (self.tmp / "devices").write_text(self.recorded)
        if lists:
            have.write_text("")
        self.stub("apt-get", "#!/bin/sh\n" + log + f'case "$*" in *update*) : > {have} ;; esac\nexit 0\n')
        self.stub("ubuntu-drivers", "#!/bin/sh\n" + log + f"[ -e {have} ] || exit 0\n"
                  f"case $1 in devices) cat {self.tmp}/devices ;; list) cat {self.tmp}/list ;; esac\n")
        names = " ".join(f"linux-modules-nvidia-{b}-raye" for b in self.raye)
        self.stub("apt-cache", "#!/bin/sh\n" + log + f"[ -e {have} ] || exit 100\n"
                  "[ $1 = pkgnames ] && { echo nvidia-driver-580; echo linux-modules-nvidia-1-raye; exit 0; }\n"
                  f'for n in {names}; do [ "$2" = "$n" ] && exit 0; done\nexit 100\n')

    def problem(self):
        f = self.state / "drivers-problem"
        return f.read_text().splitlines()[0] if f.exists() else ""

    def driver(self):
        """The one driver apt was asked for."""
        [install] = self.apt_installs()
        [name] = [w for w in install.split() if w.startswith("nvidia-driver-") and not w.endswith("-")]
        return name.removeprefix("nvidia-driver-")


# ------------------------------------------- open modules only: never closed

@pytest.mark.parametrize("raye, expected", [
    (("580", "580-open", "595-open", "620-open"), "620-open"),   # what Raye publishes today
    (("580", "580-open", "595", "595-open"), "595-open"),
    # a closed branch with a higher number does not win
    (("580-open", "595"), "580-open"),
])
def test_an_rtx_5060_gets_the_newest_open_driver(tmp_path, raye, expected):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), raye)
    assert pc.drivers(release=RAYE).returncode == 0
    assert pc.driver() == expected


@pytest.mark.parametrize("raye", [("580",), ("580", "595"), ()])
def test_an_rtx_5060_never_gets_a_closed_driver(tmp_path, raye):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), raye)
    assert pc.drivers(release=RAYE).returncode == 0
    assert pc.apt_installs() == []
    assert pc.problem() == "missing"
    # Raye looks again at the next start
    assert pc.drivers("--needed", release=RAYE).returncode == 0


def test_a_closed_recommendation_is_not_followed_for_an_rtx_5060(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("580", "595", "595-open"))
    text = pc.recorded.replace(" recommended", "").replace(
        "nvidia-driver-595 - distro non-free", "nvidia-driver-595 - distro non-free recommended")
    (tmp_path / "devices").write_text(text)
    pc.drivers(release=RAYE)
    assert pc.driver() == "595-open"


def test_the_same_rule_on_ubuntus_kernel(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,))
    signed = "nvidia-driver-{0}, (kernel modules provided by linux-modules-nvidia-{0}-generic)\n"
    (tmp_path / "list").write_text("".join(signed.format(b) for b in ("595", "580", "580-open")))
    pc.drivers(release=UBUNTU)
    assert pc.driver() == "580-open"


@pytest.mark.parametrize("first", [(GTX1060, RTX5060), (RTX5060, GTX1060)])
def test_with_an_older_card_next_to_it_the_rtx_5060_decides(tmp_path, first):
    pc = Shop(tmp_path, "gtx1060-and-rtx5060", first, ("580", "580-open", "620-open"))
    pc.drivers(release=RAYE)
    assert pc.driver() == "620-open"


# NVIDIA's table of compatible GPUs (open-gpu-kernel-modules, README.md)
@pytest.mark.parametrize("card, open_only", [
    ("2901", True),    # B200, the first Blackwell
    ("2b85", True),    # RTX 5090
    ("2d05", True),    # RTX 5060
    ("2f58", True),    # RTX 5070 Ti Laptop
    ("2e12", True),    # GB10
    ("3182", True),    # B300
    ("3041", True),    # VR NVL72, after Blackwell
    ("2342", True), ("2348", True),   # GH200, Grace Hopper
    ("2330", False),   # H100, Hopper without Grace
    ("28f8", False),   # Ada, the last before Blackwell
    ("2204", False), ("1e04", False), ("1c03", False), ("0fc6", False),
])
def test_which_cards_only_work_with_the_open_modules(tmp_path, card, open_only):
    pc = Shop(tmp_path, "rtx5060", (("0x10de", "0x" + card),), ("580",))
    pc.recorded = pc.recorded.replace("2D05", card.upper())
    pc.go()
    pc.drivers(release=RAYE)
    assert (pc.apt_installs() == []) is open_only


def test_older_cards_keep_what_they_had(tmp_path):
    for name, card, raye, expected in (("gtx1060", GTX1060, ("580", "580-open", "620-open"), "580"),
                                       ("rtx3090", RTX3090, ("580", "620-open"), "620-open"),
                                       # a Turing or newer card may use the closed one
                                       ("rtx3090", RTX3090, ("580",), "580")):
        (tmp_path / name / expected).mkdir(parents=True)
        pc = Shop(tmp_path / name / expected, name, (card,), raye)
        pc.drivers(release=RAYE)
        assert pc.driver() == expected


# ------------------------------------- a PC that already has the wrong one

def test_a_closed_driver_on_an_rtx_5060_is_replaced(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("580", "620-open"),
              installed="ii  nvidia-driver-580\nii  linux-modules-nvidia-580-raye\nii  linux-modules-nvidia-580-7.3-raye\n")
    pc.state.mkdir()
    (pc.state / "drivers-done").write_text("installed nvidia-driver-580 linux-modules-nvidia-580-raye\n")
    (pc.state / "drivers-hardware").write_text("0x10de:0x2d05\n")
    assert pc.drivers("--needed", release=RAYE).returncode == 0
    pc.drivers(release=RAYE)
    assert pc.driver() == "620-open"
    # two builds of nvidia.ko must not stay side by side
    assert "linux-modules-nvidia-580-raye- linux-modules-nvidia-580-7.3-raye-" in pc.apt_installs()[0]


def test_an_rtx_5060_put_in_a_pc_with_a_closed_driver(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",), installed="ii  nvidia-driver-580\n")
    pc.state.mkdir()
    (pc.state / "drivers-done").write_text("installed nvidia-driver-580\n")
    (pc.state / "drivers-hardware").write_text("0x10de:0x1c03\n")
    pc.drivers(release=RAYE)
    assert pc.driver() == "620-open"


CLOSED = "ii  nvidia-driver-580\nii  linux-modules-nvidia-580-raye\n"


def done_with(pc, installed="installed nvidia-driver-580\n", cards="0x10de:0x1c03\n0x10de:0x2d05\n"):
    pc.state.mkdir()
    (pc.state / "drivers-done").write_text(installed)
    (pc.state / "drivers-hardware").write_text(cards)


def to_a_virtual_machine(pc, slot):
    (pc.sys / "bus/pci/drivers/vfio-pci").mkdir(parents=True)
    (pc.sys / "bus/pci/devices" / slot / "driver").symlink_to(pc.sys / "bus/pci/drivers/vfio-pci")


def test_a_working_driver_of_an_older_card_is_never_taken_away(tmp_path):
    # 580 shows the picture of the GTX 1060 (no open driver can), and the
    # RTX 5060 cannot use it: no driver runs both
    pc = Shop(tmp_path, "gtx1060-and-rtx5060", (GTX1060, RTX5060), ("580", "620-open"), installed=CLOSED)
    done_with(pc)
    assert pc.drivers("--needed", release=RAYE).returncode == 1
    for args in ((), ("--again",)):
        assert pc.drivers(*args, release=RAYE).returncode == 0
        assert pc.apt_installs() == []


def test_an_rtx_5060_added_next_to_a_working_card_is_said(tmp_path):
    pc = Shop(tmp_path, "gtx1060-and-rtx5060", (GTX1060, RTX5060), ("580", "620-open"), installed=CLOSED)
    done_with(pc, cards="0x10de:0x1c03\n")
    assert pc.drivers(release=RAYE).returncode == 0
    assert pc.apt_installs() == [] and pc.problem() == "two"
    assert pc.drivers("--needed", release=RAYE).returncode == 1


def test_a_card_too_old_for_the_closed_driver_does_not_hold_it(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060, GT730), ("620-open",), installed=CLOSED)
    done_with(pc)
    assert pc.drivers("--needed", release=RAYE).returncode == 0


def test_a_card_given_to_a_virtual_machine_decides_nothing(tmp_path):
    for name, installed in (("kept", CLOSED), ("new", "")):
        (tmp_path / name).mkdir()
        # as recorded: the RTX 5060 is 02:00.0
        pc = Shop(tmp_path / name, "gtx1060-and-rtx5060", (GTX1060, RTX5060), ("580", "620-open"), installed=installed)
        to_a_virtual_machine(pc, "0000:02:00.0")
        pc.drivers(release=RAYE)
        assert pc.driver() == "580"
        assert pc.problem() == ("" if installed else "restart")


def test_the_only_nvidia_card_given_to_a_virtual_machine(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (INTEL, RTX5060), ("620-open",))
    to_a_virtual_machine(pc, "0000:02:00.0")
    pc.drivers(release=RAYE)
    assert pc.apt_installs() == [] and pc.problem() == ""
    assert pc.drivers("--needed", release=RAYE).returncode == 1
    # given back: it gets its driver
    (pc.sys / "bus/pci/devices/0000:02:00.0/driver").unlink()
    assert pc.drivers("--needed", release=RAYE).returncode == 0


def test_the_wrong_driver_goes_before_the_panel(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",), installed=CLOSED)
    pc.state.mkdir()
    (pc.state / "drivers-nvidia-panel").write_text("")
    pc.drivers(release=RAYE)
    assert pc.driver() == "620-open"


def test_the_old_modules_leave_nothing_behind(tmp_path):
    # raye-kernel-setup reads their .list files: a module only removed would
    # come back at the next change of kernel
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",), installed=CLOSED)
    pc.drivers(release=RAYE)
    assert pc.calls("dpkg") == ["dpkg --purge linux-modules-nvidia-580-raye"]


@pytest.mark.parametrize("installed", [
    "ii  nvidia-driver-595-open\n",
    # Ubuntu's nvidia-driver-620 is an empty package that brings 620-open
    "ii  nvidia-driver-620\nii  nvidia-driver-620-open\n"])
def test_an_open_driver_already_there_stays(tmp_path, installed):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",), installed=installed)
    pc.state.mkdir()
    (pc.state / "drivers-done").write_text("installed\n")
    (pc.state / "drivers-hardware").write_text("0x10de:0x2d05\n")
    assert pc.drivers("--needed", release=RAYE).returncode == 1


# ------------------------------------------- a first start without a network

def test_offline_is_tried_again_and_said(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",), online=False, lists=False)
    assert pc.drivers(release=RAYE).returncode == 75
    assert pc.problem() == "offline"
    assert not (pc.state / "drivers-done").exists()
    pc.go(online=True, lists=False)
    assert pc.drivers("--needed", release=RAYE).returncode == 0
    pc.drivers(release=RAYE)
    assert pc.driver() == "620-open"


def test_the_package_lists_come_before_the_question(tmp_path):
    # installed without a network, the PC has no lists: ubuntu-drivers then
    # prints nothing, and "nothing to install" was written down for good
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",), lists=False)
    pc.drivers(release=RAYE)
    assert pc.driver() == "620-open"


@pytest.mark.parametrize("update", [0, 100])
def test_lists_that_did_not_come_are_not_an_answer(tmp_path, update):
    # apt-get update ends well even when it could fetch nothing. The PC is
    # online: not told that it is offline, not tried every minute for ever
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",), lists=False)
    pc.stub("apt-get", f"#!/bin/sh\nexit {update}\n")
    assert pc.drivers(release=RAYE).returncode == 1
    assert pc.problem() == "failed"
    assert not (pc.state / "drivers-done").exists()
    assert pc.drivers("--needed", release=RAYE).returncode == 0


def test_one_broken_source_does_not_keep_the_driver_out(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",))
    log = f'echo "apt-get $*" >> {pc.log}\n'
    pc.stub("apt-get", "#!/bin/sh\n" + log + 'case "$*" in *update*) exit 100 ;; esac\nexit 0\n')
    assert pc.drivers(release=RAYE).returncode == 0
    assert pc.driver() == "620-open"


def test_a_raye_kernel_without_raye_s_lists_is_not_offline(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",))
    pc.stub("apt-cache", '#!/bin/sh\n[ "$1 $2" = "pkgnames nvidia-driver-" ] && echo nvidia-driver-580\nexit 0\n')
    assert pc.drivers(release=RAYE).returncode == 1
    assert pc.problem() == "failed"


@pytest.mark.parametrize("update", [0, 100])
def test_the_panel_alone_does_not_loop_on_a_broken_source(tmp_path, update):
    pc = Shop(tmp_path, "gtx1060", (GTX1060,), installed="ii  nvidia-driver-580\n")
    pc.state.mkdir()
    (pc.state / "drivers-nvidia-panel").write_text("")
    pc.stub("apt-get", f'#!/bin/sh\ncase "$*" in *update*) exit {update} ;; esac\nexit 0\n')
    assert pc.drivers(release=RAYE).returncode == 0
    assert not (pc.state / "drivers-nvidia-panel").exists()


def test_a_pc_that_wrote_down_nothing_without_lists_looks_once_more(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",))
    pc.state.mkdir()
    (pc.state / "drivers-done").write_text("nothing to install\n")
    (pc.state / "drivers-hardware").write_text("0x10de:0x2d05\n")
    assert pc.drivers("--needed", release=RAYE).returncode == 0
    pc.drivers(release=RAYE)
    assert pc.driver() == "620-open"


def test_a_pc_without_an_nvidia_card_asks_nobody(tmp_path):
    pc = Shop(tmp_path, "", (INTEL,), online=False, lists=False)
    assert pc.drivers(release=RAYE).returncode == 0
    assert (pc.state / "drivers-done").read_text() == "nothing to install\n"
    assert pc.log.read_text() == ""
    assert pc.drivers("--needed", release=RAYE).returncode == 1


# ---------------------------------------------------- what the person is told

def test_a_card_nvidia_no_longer_supports_is_said_once(tmp_path):
    pc = Shop(tmp_path, "gt730", (GT730,), ("580",))
    pc.drivers(release=RAYE)
    assert pc.problem() == "old"
    assert pc.drivers("--needed", release=RAYE).returncode == 1


def test_a_look_that_fails_is_not_the_end_of_support(tmp_path):
    pc = Shop(tmp_path, "rtx3090", (RTX3090,), ("620-open",))
    pc.stub("ubuntu-drivers", "#!/bin/sh\nexit 1\n")
    assert pc.drivers(release=RAYE).returncode == 1
    assert pc.problem() == "failed"
    assert not (pc.state / "drivers-done").exists()
    assert pc.drivers("--needed", release=RAYE).returncode == 0


@pytest.mark.parametrize("release", [RAYE, UBUNTU])
@pytest.mark.parametrize("card", [RTX3090, GTX1060, RTX5060])
def test_a_card_the_lists_do_not_know_is_looked_at_again(tmp_path, card, release):
    # Maxwell and later: NVIDIA still makes a driver for them
    pc = Shop(tmp_path, "gt730", (card,), ("580", "620-open"))
    assert pc.drivers(release=release).returncode == 0
    assert pc.problem() == "missing"
    assert not (pc.state / "drivers-done").exists()
    assert pc.drivers("--needed", release=release).returncode == 0


@pytest.mark.parametrize("card, old", [
    ("0fc6", True), ("12ba", True),    # Kepler
    ("1340", False),                   # the first Maxwell, in the 580 driver
])
def test_which_cards_nvidia_dropped(tmp_path, card, old):
    pc = Shop(tmp_path, "gt730", (("0x10de", "0x" + card),), ("580",))
    pc.drivers(release=RAYE)
    assert pc.problem() == ("old" if old else "missing")


def test_a_list_without_a_recommended_driver_is_enough(tmp_path):
    pc = Shop(tmp_path, "gtx1060", (GTX1060,), ("580",))
    (tmp_path / "devices").write_text(pc.recorded.replace(" recommended", ""))
    pc.drivers(release=RAYE)
    assert pc.driver() == "580"


def test_an_install_that_fails_is_said(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",))
    pc.stub("apt-get", '#!/bin/sh\ncase "$*" in *install*) exit 100 ;; esac\nexit 0\n')
    assert pc.drivers(release=RAYE).returncode == 1
    assert pc.problem() == "failed"
    assert pc.drivers("--needed", release=RAYE).returncode == 0


def test_after_the_install_only_a_restart_is_left(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",))
    pc.drivers(release=RAYE)
    said = (pc.state / "drivers-problem").read_text().splitlines()
    assert said == ["restart", Path("/proc/sys/kernel/random/boot_id").read_text().strip()]


def test_no_restart_for_a_driver_already_in(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",), installed="ii  nvidia-driver-620-open\n")
    pc.drivers("--again", release=RAYE)
    assert pc.driver() == "620-open" and pc.problem() == ""


def test_a_failed_look_says_nothing_when_the_driver_is_in(tmp_path):
    # "Check again" in Settings, without a network
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), online=False, installed="ii  nvidia-driver-620-open\n")
    assert pc.drivers("--again", release=RAYE).returncode == 75
    assert pc.problem() == ""


def test_the_install_waits_for_another_one(tmp_path):
    pc = Shop(tmp_path, "rtx5060", (RTX5060,), ("620-open",))
    pc.drivers(release=RAYE)
    assert "DPkg::Lock::Timeout=" in pc.apt_installs()[0]


# --------------------------------------------------------------- the units

@pytest.mark.parametrize("name", ["raye-drivers.service", "raye-hw-drivers.service"])
def test_no_network_yet_is_tried_again_in_the_same_start(name):
    unit = (HERE.parent / name).read_text()
    # systemd 257: a Type=oneshot unit that ends with 75 as a success is
    # never started again, whatever RestartForceExitStatus says
    assert "Type=exec" in unit
    for line in ("SuccessExitStatus=75", "RestartForceExitStatus=75", "RestartSec=1min", "StartLimitIntervalSec=0"):
        assert line in unit.splitlines()


def test_never_started_by_the_package():
    paths = (HERE.parents[2] / "debian" / "raye-release-paths").read_text().splitlines()
    [line] = [p for p in paths if "release/drivers/raye-drivers.service" in p]
    assert line.split()[-1] == "no-start"
