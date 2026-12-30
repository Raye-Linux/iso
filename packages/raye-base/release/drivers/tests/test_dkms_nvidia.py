# SPDX-License-Identifier: GPL-3.0-or-later
"""dkms-nvidia.conf: NVIDIA's DKMS package skips the Raye kernel, which GCC
cannot build for, instead of failing and leaving dpkg half done. DKMS reads
the driver's dkms.conf and then this file, in one shell."""
import re
import subprocess
from pathlib import Path

import pytest

DRIVERS = Path(__file__).resolve().parents[1]
CONF = DRIVERS / "dkms-nvidia.conf"
PATHS = DRIVERS.parents[1] / "debian" / "raye-release-paths"

# how the two kinds of driver package start their build
UBUNTU = ("unset ARCH; [ ! -h /usr/bin/cc ] && export CC=/usr/bin/gcc; env NV_VERBOSE=1 "
          "'make' KERNEL_UNAME=${kernelver} IGNORE_CC_MISMATCH=1 LD=/usr/bin/ld.bfd modules")
PLAIN = "'make' -j8 KERNEL_UNAME=${kernelver} modules"


def builds(tmp_path, kernel, make, exclusive=None):
    """True when DKMS would build for this kernel."""
    driver = tmp_path / "dkms.conf"
    driver.write_text(f'PACKAGE_NAME="nvidia"\nMAKE[0]="{make}"\n' +
                      (f"BUILD_EXCLUSIVE_KERNEL='{exclusive}'\n" if exclusive else ""))
    done = subprocess.run(
        ["bash", "-euc", 'kernelver=$1; . "$2"; . "$3"\n'
         # the test DKMS does (read_conf)
         '[[ ${BUILD_EXCLUSIVE_KERNEL-} && ! $kernelver =~ $BUILD_EXCLUSIVE_KERNEL ]] && echo skip || echo build',
         "dkms", kernel, driver, CONF], capture_output=True, text=True, check=True)
    assert done.stderr == ""
    return done.stdout == "build\n"


@pytest.mark.parametrize("kernel", ["7.3.8-r1-raye", "7.3.8-r1v3-raye", "7.0.14-44r5-raye"])
def test_ubuntus_driver_skips_the_raye_kernel(tmp_path, kernel):
    assert not builds(tmp_path, kernel, UBUNTU)


@pytest.mark.parametrize("kernel", ["7.0.0-56-generic", "7.0.0-1021-oem", "7.3.8-raye-test"])
def test_other_kernels_are_built_as_before(tmp_path, kernel):
    assert builds(tmp_path, kernel, UBUNTU)


def test_a_driver_that_does_not_ask_for_gcc_is_built(tmp_path):
    assert builds(tmp_path, "7.3.8-r1-raye", PLAIN)


def test_the_drivers_own_limit_stays_on_other_kernels(tmp_path):
    assert not builds(tmp_path, "6.8.0-1-generic", UBUNTU, exclusive="^7")
    assert builds(tmp_path, "7.0.0-56-generic", UBUNTU, exclusive="^7")


def test_dkms_finds_it_under_the_drivers_name():
    assert re.search(r"^raye-system +release/drivers/dkms-nvidia\.conf +etc/dkms/nvidia\.conf$",
                     PATHS.read_text(), re.M)
