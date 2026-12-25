# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-netwatch: a network drive whose server stopped answering is detached."""
import os
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "raye-netwatch"

MOUNTINFO = (
    "26 1 259:2 / / rw - ext4 /dev/nvme0n1p2 rw\n"
    "40 26 0:35 / /mnt/nas rw,relatime - cifs //192.168.8.222/data rw,vers=3.1.1\n"
    "41 26 0:36 / /mnt/my\\040files rw - nfs4 filer:/export rw\n"
    "42 26 0:37 / /home/ana/Network/box rw - fuse.sshfs ana@box.lan:/srv rw\n"
    "43 26 0:38 / /mnt/ok rw - cifs //10.0.0.5/share rw\n"
    "44 26 0:39 / /mnt/trigger rw - autofs systemd-1 rw\n"
)


class NetWatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "mountinfo").write_text(MOUNTINFO)
        (self.root / "dead").write_text("")
        self.tool("umount", 'echo "$@" >> "$FAKE_DIR/umount.log"')
        self.tool("notify", 'echo "$@" >> "$FAKE_DIR/notify.log"')

    def tool(self, name, body):
        path = self.root / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def dead(self, *hosts):
        (self.root / "dead").write_text("\n".join(hosts) + "\n")

    def run_script(self, *args):
        env = dict(
            os.environ,
            FAKE_DIR=str(self.root),
            RAYE_NETWATCH_MOUNTINFO=str(self.root / "mountinfo"),
            RAYE_NETWATCH_DEAD_FILE=str(self.root / "dead"),
            RAYE_NETWATCH_UMOUNT=str(self.root / "umount"),
            RAYE_NETWATCH_NOTIFY=str(self.root / "notify"),
        )
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), *args],
            env=env, capture_output=True, text=True, timeout=30,
        )

    def log(self, name):
        path = self.root / name
        return path.read_text().splitlines() if path.exists() else []

    def test_list_reads_only_network_mounts(self):
        out = self.run_script("list").stdout.splitlines()
        self.assertEqual(
            out,
            [
                "/mnt/nas\t192.168.8.222\t445",
                "/mnt/my files\tfiler\t2049",
                "/home/ana/Network/box\tbox.lan\t22",
                "/mnt/ok\t10.0.0.5\t445",
            ],
        )

    def test_dead_server_is_detached_after_three_misses(self):
        self.dead("192.168.8.222")
        for _ in range(2):
            self.run_script("check", "--state", str(self.root / "state"))
            self.assertEqual(self.log("umount.log"), [])
        self.run_script("check", "--state", str(self.root / "state"))
        self.assertEqual(self.log("umount.log"), ["-l -c /mnt/nas"])

    def test_notification_names_the_drive(self):
        self.dead("192.168.8.222")
        for _ in range(3):
            self.run_script("check", "--state", str(self.root / "state"))
        note = self.log("notify.log")
        self.assertEqual(len(note), 1)
        self.assertIn("nas", note[0])
        self.assertIn("not responding", note[0])

    def test_an_answer_resets_the_count(self):
        state = str(self.root / "state")
        self.dead("192.168.8.222")
        self.run_script("check", "--state", state)
        self.run_script("check", "--state", state)
        self.dead()
        self.run_script("check", "--state", state)
        self.dead("192.168.8.222")
        self.run_script("check", "--state", state)
        self.run_script("check", "--state", state)
        self.assertEqual(self.log("umount.log"), [])

    def test_nfs_is_forced_and_other_drives_are_left_alone(self):
        self.dead("filer")
        for _ in range(3):
            self.run_script("check", "--state", str(self.root / "state"))
        self.assertEqual(self.log("umount.log"), ["-l -f -c /mnt/my files"])

    def test_a_long_pause_is_not_a_dead_server(self):
        # a suspended PC wakes with its network not yet back: counts start over
        state = self.root / "state"
        self.dead("192.168.8.222")
        self.run_script("check", "--state", str(state))
        self.run_script("check", "--state", str(state))
        os.utime(state, (1, 1))
        self.run_script("check", "--state", str(state))
        self.assertEqual(self.log("umount.log"), [])

    def test_a_failing_umount_is_retried_and_does_not_notify_twice(self):
        self.tool("umount", 'echo "$@" >> "$FAKE_DIR/umount.log"; exit 32')
        self.dead("192.168.8.222")
        for _ in range(5):
            self.run_script("check", "--state", str(self.root / "state"))
        self.assertGreaterEqual(len(self.log("umount.log")), 2)
        self.assertEqual(self.log("notify.log"), [])

    def start_run(self, findmnt):
        self.tool("findmnt", findmnt)
        env = dict(
            os.environ,
            FAKE_DIR=str(self.root),
            RAYE_NETWATCH_MOUNTINFO=str(self.root / "mountinfo"),
            RAYE_NETWATCH_DEAD_FILE=str(self.root / "dead"),
            RAYE_NETWATCH_UMOUNT=str(self.root / "umount"),
            RAYE_NETWATCH_NOTIFY=str(self.root / "notify"),
            RAYE_NETWATCH_FINDMNT=str(self.root / "findmnt"),
        )
        proc = subprocess.Popen(
            [sys.executable, "-I", str(SCRIPT), "run", "--state", str(self.root / "state")],
            env=env, start_new_session=True, stdout=subprocess.DEVNULL,
        )
        self.addCleanup(proc.wait)
        self.addCleanup(os.killpg, proc.pid, signal.SIGKILL)
        return proc

    def command_of(self, proc):
        return Path("/proc/%d/cmdline" % proc.pid).read_bytes().split(b"\0")[0]

    def wait_for(self, condition):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if condition():
                return True
            time.sleep(0.05)
        return False

    def test_without_a_network_drive_no_python_stays_in_memory(self):
        (self.root / "mountinfo").write_text("26 1 259:2 / / rw - ext4 /dev/nvme0n1p2 rw\n")
        proc = self.start_run('case "$*" in *--poll*) exec sleep 30;; esac; exit 0')
        self.assertTrue(self.wait_for(lambda: self.command_of(proc) == b"/bin/sh"))

    def test_a_drive_mounted_later_is_watched(self):
        (self.root / "mountinfo").write_text("26 1 259:2 / / rw - ext4 /dev/nvme0n1p2 rw\n")
        (self.root / "later").write_text(MOUNTINFO)
        self.dead("192.168.8.222")
        self.start_run(
            'case "$*" in\n'
            '*--poll*) sleep 1; cp "$FAKE_DIR/later" "$FAKE_DIR/mountinfo";;\n'
            '*) grep cifs "$FAKE_DIR/mountinfo"; exit 0;;\n'
            'esac')
        state = self.root / "state"
        self.assertTrue(self.wait_for(lambda: state.exists() and "/mnt/nas" in state.read_text()))


# as root of a namespace of its own, where nothing of this PC can be detached
IN_A_NAMESPACE = """
import importlib.machinery, importlib.util, os, subprocess, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("netwatch", sys.argv[1])
netwatch = importlib.util.module_from_spec(importlib.util.spec_from_loader("netwatch", loader))
loader.exec_module(netwatch)
os.chdir(sys.argv[2])
top = os.getcwd()
def mount(path):
    os.makedirs(path)
    subprocess.run(["mount", "-t", "tmpfs", "none", path], check=True)
mount(top + "/system/drive")
mount(top + "/home/net/drive")
print(netwatch.detach(top + "/home/net/drive", "fuse.sshfs"), os.path.ismount(top + "/home/net/drive"))
os.rename(top + "/home/net", top + "/home/old")
os.symlink(top + "/system", top + "/home/net")
print(netwatch.detach(top + "/home/net/drive", "fuse.sshfs"), os.path.ismount(top + "/system/drive"))
os.symlink(top + "/system/drive", top + "/home/old/link")
print(netwatch.detach(top + "/home/old/link", "nfs4"), os.path.ismount(top + "/system/drive"))
print(netwatch.detach(top + "/gone/drive", "cifs"), netwatch.detach("/", "cifs"))
"""


@unittest.skipIf(subprocess.run(["unshare", "-rm", "true"], capture_output=True).returncode, "no namespaces here")
class Detach(unittest.TestCase):
    def test_a_link_on_the_way_never_leads_to_another_drive(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if not k.startswith("RAYE_NETWATCH_")}
            done = subprocess.run(["unshare", "-rm", sys.executable, "-c", IN_A_NAMESPACE, str(SCRIPT), tmp],
                                  env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.stderr, "")
        self.assertEqual(done.stdout.split("\n")[:4], ["True False", "False True", "False True", "False False"])


if __name__ == "__main__":
    unittest.main()
