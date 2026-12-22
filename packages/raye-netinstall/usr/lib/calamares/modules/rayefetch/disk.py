# SPDX-License-Identifier: GPL-3.0-or-later
"""The new system's disk: its room, and whether it kept what was written.

The same checks as Raye Setup's own copy step (rayecopy). They are here too
because the released Setup this package works with may not have that step."""
import os
import re
import subprocess

MEDIA = "/run/raye-setup/media"
KMSG = "/dev/kmsg"
DEVICE = re.compile(r"(?:I/O error, dev |on dev |\(device )([\w-]+)")
LOST_WRITE = re.compile(r"op 0x[0-9a-f]+:\(WRITE|\bwr [1-9]|lost \w* ?page write|forced readonly|"
                        r"Remounting filesystem read-only", re.I)


def lost_writes(kernel, target):
    """The kernel's lines about writes the target disk did not keep. rsync does
    not see them: its files are still in memory when it ends."""
    return [line for line in kernel if LOST_WRITE.search(line) and set(DEVICE.findall(line)) & set(target)]


def gigabytes(size):
    return f"{size / 1000 ** 3:.1f} GB"


def free_bytes(path):
    """Room on the volume that holds path, which may not exist yet."""
    while not os.path.exists(path) and path != "/":
        path = os.path.dirname(path)
    room = os.statvfs(path)
    return room.f_bavail * room.f_frsize


def media_is_bad():
    try:
        with open(MEDIA, encoding="utf-8", errors="replace") as f:
            return "state=bad" in f.read(4096).split()
    except OSError:
        return False


def target_names(root):
    """Kernel names of what is mounted on the new system, and of their disks."""
    try:
        done = subprocess.run(["findmnt", "-rnRo", "SOURCE", root], capture_output=True, text=True, timeout=20)
        sources = {re.sub(r"\[.*\]$", "", s) for s in done.stdout.split() if s.startswith("/dev/")}
        if not sources:
            return set()
        done = subprocess.run(["lsblk", "-rnso", "KNAME", *sorted(sources)], capture_output=True, text=True, timeout=20)
        return set(done.stdout.split())
    except (OSError, subprocess.SubprocessError):
        return set()


class KernelLog:
    """What the kernel says from now on."""

    def __init__(self):
        try:
            self.fd = os.open(KMSG, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            os.lseek(self.fd, 0, os.SEEK_END)
        except OSError:
            self.fd = None

    def lines(self):
        found = []
        while self.fd is not None:
            try:
                record = os.read(self.fd, 8192).decode("utf-8", "replace")
            except BrokenPipeError:
                continue    # older lines were overwritten: go on with the next
            except OSError:
                break
            found.append(record.partition(";")[2].splitlines()[0] if ";" in record else record)
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        return found


def flush(root):
    """Everything copied is written to the disk now. [] or what went wrong."""
    try:
        done = subprocess.run(["findmnt", "-rnRo", "TARGET", root], capture_output=True, text=True, timeout=20)
        targets = done.stdout.split() or [root]
    except (OSError, subprocess.SubprocessError):
        targets = [root]
    said = []
    for target in targets:
        done = subprocess.run(["sync", "-f", target], capture_output=True, text=True, errors="replace",
                              env=dict(os.environ, LC_ALL="C"))
        if done.returncode != 0:
            said.append(done.stderr.strip() or f"sync {done.returncode}")
    return said
