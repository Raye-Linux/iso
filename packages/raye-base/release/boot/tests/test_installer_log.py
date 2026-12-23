"""The image's name in the installer's log can be read by everyone.

raye-installer-log.conf, run for real by systemd-tmpfiles in a folder of
its own. Without it Ubuntu's sign-in migration fails at every sign-in.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

CONF = Path(__file__).resolve().parent.parent / "raye-installer-log.conf"
TOOL = shutil.which("systemd-tmpfiles")

pytestmark = pytest.mark.skipif(not TOOL or os.geteuid() != 0, reason="needs root and systemd-tmpfiles")


def run(root):
    (root / "etc").mkdir()
    (root / "etc/passwd").write_text("root:x:0:0::/root:/bin/sh\n")
    (root / "etc/group").write_text("root:x:0:\n")
    done = subprocess.run([TOOL, "--create", f"--root={root}", CONF], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_only_the_name_of_the_image_becomes_readable(tmp_path):
    log = tmp_path / "var/log/installer"
    log.mkdir(parents=True)
    for name in ("media-info", "session.log"):
        (log / name).write_text("Raye Linux 4.0 - amd64\n")
        (log / name).chmod(0o600)
    run(tmp_path)
    assert (log / "media-info").stat().st_mode & 0o777 == 0o644
    assert (log / "session.log").stat().st_mode & 0o777 == 0o600


def test_a_pc_without_the_log_is_left_alone(tmp_path):
    run(tmp_path)
    assert not (tmp_path / "var").exists()
