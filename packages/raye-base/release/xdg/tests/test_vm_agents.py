# SPDX-License-Identifier: GPL-3.0-or-later
"""The guest agents of a VM start only inside one."""
import os
import pathlib
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
XDG = HERE.parent
WRAPPER = XDG / "raye-vm-only"
VMWARE = XDG / "autostart" / "vmware-user.desktop"
SPICE = XDG / "autostart" / "spice-vdagent.desktop"


def run(virt_exit, *argv):
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        detect = d / "systemd-detect-virt"
        detect.write_text(f"#!/bin/sh\nexit {virt_exit}\n")
        ran = d / "ran"
        tool = d / "tool"
        tool.write_text(f"#!/bin/sh\necho \"$@\" > {ran}\n")
        for f in (detect, tool):
            f.chmod(0o755)
        env = dict(os.environ, PATH=f"{d}:{os.environ['PATH']}")
        subprocess.run([str(WRAPPER), *argv[:0], str(tool), *argv], env=env, check=False)
        return ran.exists()


class VmOnly(unittest.TestCase):
    def test_runs_the_agent_in_a_vm(self):
        self.assertTrue(run(0, "-x"))

    def test_does_nothing_on_real_hardware(self):
        self.assertFalse(run(1, "-x"))

    def test_vmware_entry_goes_through_the_wrapper_and_keeps_its_name(self):
        text = VMWARE.read_text()
        self.assertIn("Exec=/usr/libexec/raye-vm-only /usr/bin/vmware-user-suid-wrapper", text)
        self.assertIn("X-KDE-autostart-phase=1", text)

    def test_spice_entry_goes_through_the_wrapper(self):
        self.assertIn("Exec=/usr/libexec/raye-vm-only /usr/bin/spice-vdagent", SPICE.read_text())


if __name__ == "__main__":
    unittest.main()
