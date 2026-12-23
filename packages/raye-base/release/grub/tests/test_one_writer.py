"""One program at a time writes the boot menu's state file."""
import os
import pathlib
import re
import subprocess

GRUB = pathlib.Path(__file__).resolve().parents[1]
BASE = GRUB.parents[1]
# as GRUB's own tool: read all, empty the file, write all; slower, so that two always meet
TOOL = '''#!/bin/sh
file=$1; what=$2; shift 2
old=$(cat "$file")
[ "$what" = list ] && { echo "$old"; exit 0; }
: > "$file"
sleep 0.2
for pair in "$@"; do old=$(echo "$old" | grep -v "^${pair%%=*}="; echo "$pair"); done
echo "$old" > "$file"
'''


def test_two_programs_at_once_lose_nothing(tmp_path):
    env = tmp_path / "grub" / "grubenv"
    env.parent.mkdir()
    env.write_text("raye_gfx_fails=1\nraye_gfx_trying=failed\n")
    tool = tmp_path / "grub-editenv"
    tool.write_text(TOOL)
    tool.chmod(0o755)
    login = tmp_path / "loginctl"
    login.write_text('#!/bin/sh\ncase $1 in list-sessions) echo 1;; *) echo "Class=user Type=wayland State=active";; esac\n')
    login.chmod(0o755)
    path = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "RAYE_GRUBENV": str(env), "LOGINCTL": str(login),
            "RAYE_AMD_DCE": "/bin/true", "RAYE_GFX_SEEN": str(tmp_path / "seen"), "RAYE_CMDLINE": "/dev/null"}
    other = 'for i in 1 2 3; do flock "$(dirname "$RAYE_GRUBENV")" grub-editenv "$RAYE_GRUBENV" set other$i=1; done'
    second = subprocess.Popen(["sh", "-c", other], env=path)
    subprocess.run(["sh", str(GRUB / "raye-graphics-ok")], env=path, check=True, timeout=30)
    assert second.wait(30) == 0
    lines = env.read_text().split()
    assert {"raye_gfx_fails=0", "raye_gfx_try_fails=1", "other1=1", "other2=1", "other3=1"} <= set(lines)


def test_every_program_of_ours_takes_the_lock():
    for name in ("release/grub/raye-graphics-ok", "release/grub/raye-amd-dce", "release/grub/raye-graphics-retry",
                 "release/kernel/raye-kernel-setup", "debian/raye-system.postinst"):
        for line in (BASE / name).read_text().splitlines():
            if re.search(r"\bgrub-(editenv .*\bset|set-default|reboot) ", line) and not line.lstrip().startswith("#"):
                assert "flock -w 30 " in line, (name, line)


def test_the_answer_waits_for_ubuntus_two_writers():
    unit = (GRUB / "raye-graphics-ok.service").read_text()
    assert "After=grub2-common.service grub-initrd-fallback.service" in unit
