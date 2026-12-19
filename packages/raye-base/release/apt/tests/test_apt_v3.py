# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the opt-in x86-64-v3 (amd64v3) APT architecture variant."""
import os
import pathlib
import subprocess

import pytest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "raye-apt-v3"
SERVICE = HERE.parent / "raye-apt-v3.service"
PATHS = HERE.parents[2] / "debian" / "raye-release-paths"

V3_FLAGS = (
    "fpu vme de pse tsc msr pae mce cx8 apic sep mtrr pge mca cmov pat pse36 "
    "clflush mmx fxsr sse sse2 syscall nx lm constant_tsc rep_good nopl "
    "cx16 lahf_lm popcnt sse4_1 sse4_2 ssse3 avx avx2 bmi1 bmi2 f16c fma abm "
    "movbe xsave"
)

V2_FLAGS = (
    "fpu vme de pse tsc msr pae mce cx8 apic sep mtrr pge mca cmov pat pse36 "
    "clflush mmx fxsr sse sse2 syscall nx lm constant_tsc rep_good nopl "
    "cx16 lahf_lm popcnt sse4_1 sse4_2 ssse3"
)


def run_v3(tmp_path, *args, flags=V3_FLAGS, arch="x86_64", extra_env=None):
    root = tmp_path / "root"
    root.mkdir(exist_ok=True)
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text(f"processor\t: 0\nflags\t\t: {flags}\n")
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "RAYE_APT_V3_ROOT": str(root),
        "RAYE_CPUINFO": str(cpuinfo),
        "RAYE_ARCH": arch,
    }
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        [str(SCRIPT), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return proc, root


def test_shipped_in_raye_release_paths():
    text = PATHS.read_text()
    assert "release/apt/raye-apt-v3" in text
    assert "usr/libexec/raye-apt-v3" in text
    assert "release/apt/raye-apt-v3.service" in text
    assert "usr/lib/systemd/system/raye-apt-v3.service" in text
    assert os.access(SCRIPT, os.X_OK)
    assert "ExecStart=/usr/libexec/raye-apt-v3 apply" in SERVICE.read_text()


def test_check_accepts_v3_and_lzcnt_alias(tmp_path):
    proc, _ = run_v3(tmp_path, "check", flags=V3_FLAGS)
    assert proc.returncode == 0, proc.stderr

    lzcnt_flags = V3_FLAGS.replace(" abm ", " lzcnt ")
    proc, _ = run_v3(tmp_path, "check", flags=lzcnt_flags)
    assert proc.returncode == 0, proc.stderr


def test_check_rejects_v2_and_non_x86(tmp_path):
    proc, _ = run_v3(tmp_path, "check", flags=V2_FLAGS)
    assert proc.returncode == 1
    assert "avx2" in proc.stderr

    proc, _ = run_v3(tmp_path, "check", flags=V3_FLAGS, arch="aarch64")
    assert proc.returncode == 1


def test_enable_writes_valid_apt_config_on_v3(tmp_path):
    proc, root = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS)
    assert proc.returncode == 0, proc.stderr
    conf = root / "etc/apt/apt.conf.d/99enable-amd64v3"
    assert conf.is_file()
    text = conf.read_text()
    assert 'APT::Architecture-Variants "amd64v3";' in text
    assert "Managed by /usr/libexec/raye-apt-v3" in text

    try:
        out = subprocess.run(
            ["apt-config", "-o", "Dir::Etc::parts=/dev/null", "-c", str(conf), "dump"],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except FileNotFoundError:
        pytest.skip("apt-config is not installed here")
    assert out.returncode == 0, out.stderr
    assert 'APT::Architecture-Variants "amd64v3";' in out.stdout


def test_apply_falls_back_safely_on_non_v3_cpu(tmp_path):
    # Enable on a v3 CPU, then simulate moving the disk to a v2 CPU.
    proc, root = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS)
    assert proc.returncode == 0
    conf = root / "etc/apt/apt.conf.d/99enable-amd64v3"
    assert conf.exists()

    proc, _ = run_v3(tmp_path, "apply", flags=V2_FLAGS)
    assert proc.returncode == 0
    assert not conf.exists()


def test_disable_and_enable_opt_out(tmp_path):
    proc, root = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS)
    assert proc.returncode == 0
    conf = root / "etc/apt/apt.conf.d/99enable-amd64v3"
    off = root / "etc/raye/amd64v3.off"
    assert conf.exists()

    proc, _ = run_v3(tmp_path, "disable", flags=V3_FLAGS)
    assert proc.returncode == 0
    assert off.exists()
    assert not conf.exists()

    # Subsequent apply respects the opt-out sentinel.
    proc, _ = run_v3(tmp_path, "apply", flags=V3_FLAGS)
    assert proc.returncode == 0
    assert not conf.exists()

    # Enable refuses on non-v3 hardware.
    proc, _ = run_v3(tmp_path, "enable", "--yes", flags=V2_FLAGS)
    assert proc.returncode == 1
    assert off.exists()
    assert not conf.exists()

    # Enable succeeds on v3 hardware and restores config.
    proc, _ = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS)
    assert proc.returncode == 0
    assert not off.exists()
    assert conf.exists()


def test_custom_user_config_is_never_clobbered(tmp_path):
    root = tmp_path / "root"
    conf = root / "etc/apt/apt.conf.d/99enable-amd64v3"
    conf.parent.mkdir(parents=True)
    custom = '// user custom config\nAPT::Architecture-Variants "";\n'
    conf.write_text(custom)

    proc, _ = run_v3(tmp_path, "apply", flags=V3_FLAGS)
    assert proc.returncode == 0
    assert conf.read_text() == custom

    proc, _ = run_v3(tmp_path, "apply", flags=V2_FLAGS)
    assert proc.returncode == 0
    assert conf.read_text() == custom

    proc, _ = run_v3(tmp_path, "status", flags=V3_FLAGS)
    assert proc.returncode == 0
    assert "config: custom" in proc.stdout


def test_dpkg_root_skips_host_cpu_bake(tmp_path):
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text(f"processor\t: 0\nflags\t\t: {V3_FLAGS}\n")
    fake_root = tmp_path / "img"
    fake_root.mkdir()
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "DPKG_ROOT": str(fake_root),
        "RAYE_CPUINFO": str(cpuinfo),
        "RAYE_ARCH": "x86_64",
    }
    proc = subprocess.run([str(SCRIPT), "apply"], env=env, capture_output=True, text=True)
    assert proc.returncode == 0
    assert not (fake_root / "etc/apt/apt.conf.d/99enable-amd64v3").exists()


def test_apply_never_switches_a_v3_cpu_on_its_own(tmp_path):
    proc, root = run_v3(tmp_path, "apply", flags=V3_FLAGS)
    assert proc.returncode == 0, proc.stderr
    assert not (root / "etc/apt/apt.conf.d/99enable-amd64v3").exists()
    assert not (root / "etc/raye/amd64v3.on").exists()

    proc, _ = run_v3(tmp_path, "status", flags=V3_FLAGS)
    assert "opt-in: no" in proc.stdout
    assert "config: disabled" in proc.stdout


def test_enable_without_yes_warns_and_changes_nothing(tmp_path):
    proc, root = run_v3(tmp_path, "enable", flags=V3_FLAGS)
    assert proc.returncode == 3
    assert "will not start on a processor without x86-64-v3" in proc.stderr
    assert "--yes" in proc.stderr
    assert not (root / "etc/apt/apt.conf.d/99enable-amd64v3").exists()
    assert not (root / "etc/raye/amd64v3.on").exists()


def test_enable_yes_records_the_opt_in_and_warns(tmp_path):
    proc, root = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS)
    assert proc.returncode == 0, proc.stderr
    assert "will not start on a processor without x86-64-v3" in proc.stderr
    assert (root / "etc/raye/amd64v3.on").exists()
    assert (root / "etc/apt/apt.conf.d/99enable-amd64v3").exists()

    proc, _ = run_v3(tmp_path, "apply", flags=V3_FLAGS)
    assert proc.returncode == 0
    assert (root / "etc/apt/apt.conf.d/99enable-amd64v3").exists()

    proc, _ = run_v3(tmp_path, "status", flags=V3_FLAGS)
    assert "opt-in: yes" in proc.stdout


def test_already_switched_pc_stays_switched(tmp_path):
    # A PC switched by raye-base 1.0.42/1.0.43 has the managed file, no opt-in marker.
    root = tmp_path / "root"
    conf = root / "etc/apt/apt.conf.d/99enable-amd64v3"
    conf.parent.mkdir(parents=True)
    conf.write_text('// Managed by /usr/libexec/raye-apt-v3.\nAPT::Architecture-Variants "amd64v3";\n')

    proc, _ = run_v3(tmp_path, "apply", flags=V3_FLAGS)
    assert proc.returncode == 0, proc.stderr
    assert conf.exists()
    assert (root / "etc/raye/amd64v3.on").exists()


def test_disable_clears_the_opt_in(tmp_path):
    proc, root = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS)
    assert proc.returncode == 0
    proc, _ = run_v3(tmp_path, "disable", flags=V3_FLAGS)
    assert proc.returncode == 0
    assert not (root / "etc/raye/amd64v3.on").exists()
    proc, _ = run_v3(tmp_path, "apply", flags=V3_FLAGS)
    assert not (root / "etc/apt/apt.conf.d/99enable-amd64v3").exists()


def test_postrm_removes_the_opt_in_marker():
    postrm = (HERE.parents[2] / "debian" / "raye-system.postrm").read_text()
    assert "etc/raye/amd64v3.on" in postrm


def stub_tools(tmp_path, installed):
    """Fake dpkg-query/apt-get: `installed` lists the packages dpkg reports as installed."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / "apt.log"
    (bin_dir / "dpkg-query").write_text(
        "#!/bin/sh\n"
        "for p in " + " ".join(installed) + "; do\n"
        '  printf "%s install ok installed\\n" "$p"\n'
        "done\n"
    )
    (bin_dir / "apt-get").write_text(f'#!/bin/sh\necho "$*" >> {log}\nexit ${{APT_RC:-0}}\n')
    (bin_dir / "apt-cache").write_text(
        '#!/bin/sh\n[ "$1" = show ] || exit 1\ncase " $APT_HAS " in *" $2 "*) exit 0 ;; esac\nexit 100\n'
    )
    for f in ("dpkg-query", "apt-get", "apt-cache"):
        (bin_dir / f).chmod(0o755)
    env = {
        "PATH": f"{bin_dir}:" + os.environ.get("PATH", "/usr/bin:/bin"),
        "RAYE_APT_V3_KERNEL": "1",
    }
    return env, log


def test_enable_installs_the_v3_kernel_with_the_raye_kernel(tmp_path):
    env, log = stub_tools(tmp_path, ["linux-image-raye", "linux-modules-nvidia-580-open-raye"])
    proc, _ = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0, proc.stderr
    lines = log.read_text().splitlines()
    assert any(l.startswith("install") and "raye-kernel-v3 " in l + " " and
               "raye-kernel-v3-nvidia-580-open" in l for l in lines), lines


def test_enable_skips_the_kernel_without_the_raye_kernel(tmp_path):
    env, log = stub_tools(tmp_path, [])
    proc, root = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0, proc.stderr
    assert (root / "etc/apt/apt.conf.d/99enable-amd64v3").exists()
    assert not log.exists() or "install" not in log.read_text()


def test_enable_keeps_amd64v3_when_the_kernel_install_fails(tmp_path):
    env, log = stub_tools(tmp_path, ["linux-image-raye"])
    env["APT_RC"] = "100"
    proc, root = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0, proc.stderr
    assert "generic" in proc.stderr
    assert (root / "etc/apt/apt.conf.d/99enable-amd64v3").exists()


def test_apply_never_installs_a_kernel(tmp_path):
    env, log = stub_tools(tmp_path, ["linux-image-raye"])
    proc, _ = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS, extra_env=env)
    log.unlink()
    proc, _ = run_v3(tmp_path, "apply", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0
    assert not log.exists()


def test_disable_removes_only_installed_v3_kernel_packages(tmp_path):
    env, log = stub_tools(tmp_path, ["linux-image-raye", "raye-kernel-v3", "raye-kernel-v3-nvidia-580-open"])
    proc, _ = run_v3(tmp_path, "disable", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0, proc.stderr
    text = log.read_text()
    assert "remove" in text and "raye-kernel-v3 " in text and "raye-kernel-v3-nvidia-580-open" in text


def test_disable_without_v3_kernel_runs_no_apt(tmp_path):
    env, log = stub_tools(tmp_path, ["linux-image-raye"])
    proc, _ = run_v3(tmp_path, "disable", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0
    assert not log.exists()


def test_enable_adds_v3_modules_apt_has_and_skips_the_rest(tmp_path):
    env, log = stub_tools(tmp_path, ["linux-image-raye", "linux-modules-broadcom-sta-raye",
                                     "linux-modules-foo-raye", "linux-modules-nvidia-580-raye"])
    env["APT_HAS"] = "raye-kernel-v3-modules-broadcom-sta"
    proc, _ = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0, proc.stderr
    inst = [l for l in log.read_text().splitlines() if l.startswith("install")]
    assert inst, log.read_text()
    assert "raye-kernel-v3-modules-broadcom-sta" in inst[0]
    assert "raye-kernel-v3-modules-foo" not in inst[0]
    assert "raye-kernel-v3-nvidia-580" in inst[0]
    assert "raye-kernel-v3-modules-nvidia" not in inst[0]


def test_disable_removes_v3_module_packages(tmp_path):
    env, log = stub_tools(tmp_path, ["raye-kernel-v3", "raye-kernel-v3-modules-broadcom-sta"])
    proc, _ = run_v3(tmp_path, "disable", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0
    assert "raye-kernel-v3-modules-broadcom-sta" in log.read_text()


def test_enable_adds_the_v3_kernel_during_the_raye_kernel_trial(tmp_path):
    # the trial boot runs linux-image-<ver>-raye before linux-raye/linux-image-raye go in
    env, log = stub_tools(tmp_path, ["linux-image-7.3.8-r1-raye"])
    env["RAYE_KERNEL_RELEASE"] = "7.3.8-r1-raye"
    proc, _ = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0, proc.stderr
    assert any(l.startswith("install") and "raye-kernel-v3" in l for l in log.read_text().splitlines())


def test_enable_skips_the_kernel_on_ubuntus_kernel(tmp_path):
    env, log = stub_tools(tmp_path, ["linux-image-7.3.8-r1-raye"])
    env["RAYE_KERNEL_RELEASE"] = "7.0.0-48-generic"
    proc, _ = run_v3(tmp_path, "enable", "--yes", flags=V3_FLAGS, extra_env=env)
    assert proc.returncode == 0
    assert not log.exists() or "install" not in log.read_text()
