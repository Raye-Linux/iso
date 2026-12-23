# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-speed-test and raye-speed-ab: nothing personal, settings put back,
honest verdicts."""
import importlib.machinery
import importlib.util
import json
import pathlib
import subprocess
import sys
import zipfile

import pytest

BASE = pathlib.Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True


def load(name, file):
    loader = importlib.machinery.SourceFileLoader(name, str(BASE / file))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


speed, ab = load("profile_diff", "profile_diff.sh"), load("run_ab", "run_ab.sh")


# ------------------------------------------------------ nothing personal

@pytest.mark.parametrize("secret", [
    "192.168.8.185", "fe80::3b3f:a973:ab32:37a6", "2001:db8:1:2:3:4:5:6", "BC:24:11:C5:3B:A6",
    "aa6fcb89-2bd4-4f31-a927-986c2bb36c14", "0123456789abcdef0123456789abcdef",
    "/home/marie/Bank/letter.odt", "/run/media/marie/USB/x", "/mnt/films/x", "Marie", "marie-laptop", "S4EWNX0R1234"])
def test_personal_things_are_taken_out(secret):
    words = {"Marie", "marie-laptop", "S4EWNX0R1234"}
    text = speed.clean(f'open("{secret}") = 3', words)
    assert secret not in text and "marie" not in text.lower()


def test_versions_and_times_stay():
    for text in ("7.3.8-r1-raye", "259.9-0ubuntu0.1", "595.71.05", "10:15:30", "Mesa 26.2.4", "1.627s NetworkManager.service"):
        assert speed.clean(text, {"marie"}) == text


def test_only_files_of_the_system_keep_their_name():
    assert speed.safe_path("/usr/lib/x86_64-linux-gnu/libQt6Core.so.6") == "/usr/lib/x86_64-linux-gnu/libQt6Core.so.6"
    assert speed.safe_path("/home/marie/a") == "/home/..."
    assert speed.safe_path("/etc/NetworkManager/system-connections/Box de Marie") == "/etc/..."
    assert speed.safe_path("/dev/disk/by-id/ata-Samsung_S4EWNX0R1234") == "/dev/..."
    assert speed.safe_path("/usr/local/marie") == "/usr/..."


def test_units_of_the_person_and_disks_have_no_name():
    assert speed.safe_unit("run-media-marie-USB.mount") == "<disk>.mount"
    assert speed.safe_unit("dev-disk-by\\x2duuid-aa6fcb89.device") == "<disk>.device"
    assert "marie" not in speed.safe_unit("backup-marie.service")
    assert "marie" not in speed.safe_unit("openvpn@marie.service")
    assert speed.safe_unit("graphical.target") == "graphical.target"


def test_a_trace_becomes_counts_without_names(tmp_path):
    log = tmp_path / "t"
    log.write_text('10 1.5 openat(AT_FDCWD, "/home/marie/secret.txt", O_RDONLY) = 3 <0.000100>\n'
                   '10 1.6 openat(AT_FDCWD, "/usr/share/none", O_RDONLY) = -1 ENOENT (No such file or directory) <0.000010>\n'
                   '11 1.7 futex(0x1, FUTEX_WAIT) = 0 <9.000000>\n'
                   '11 1.8 <... read resumed>""..., 10) = 10 <0.500000>\n'
                   '11 1.9 +++ exited with 0 +++\n')
    out = speed.trace_summary(str(log))
    assert out["calls"]["openat"] == [2, 0.0001] and out["not_found"] == 1
    assert out["slowest"][0][1] == "read"                       # waiting (futex) is not work
    assert "marie" not in json.dumps(out) and "secret" not in json.dumps(out)


def test_the_file_is_cleaned_and_fits_discord(tmp_path, monkeypatch):
    monkeypatch.setattr(speed, "LIMIT", 30000)
    import random
    noise = "".join(random.Random(1).choices("abcdefghij \n", k=400000))
    path = speed.pack({"a.txt": "marie " + noise, "b.json": {"x": "marie"}}, {"marie"}, str(tmp_path))
    with zipfile.ZipFile(path) as z:
        texts = [z.read(n).decode() for n in z.namelist()]
        assert json.loads(z.read("raye-speed/b.json"))
    assert (tmp_path / path).stat().st_size <= 30000
    assert not any("marie" in t for t in texts)


def test_the_kernel_command_line_shows_no_disk(monkeypatch):
    real = speed.read
    monkeypatch.setattr(speed, "read", lambda p, d="": "root=UUID=aa cryptdevice=/dev/x:marie quiet mitigations=auto"
                        if p == "/proc/cmdline" else real(p, d))
    assert speed.knobs()["cmdline"] == ["root=...", "cryptdevice=...", "quiet", "mitigations=auto"]


# ------------------------------------------------------ settings put back

def epp_pc(monkeypatch, tmp_path, fail_after=None):
    files = [tmp_path / f"cpu{i}" for i in range(2)]
    files[0].write_text("balance_performance")
    files[1].write_text("power")
    monkeypatch.setattr(speed.glob, "glob", lambda p: [str(f) for f in files] if "energy_performance" in p else [])
    monkeypatch.setattr(speed.os, "geteuid", lambda: 0)
    monkeypatch.setattr(speed, "on_mains", lambda: True)
    monkeypatch.setattr(speed.time, "sleep", lambda s: None)
    monkeypatch.setattr(speed, "package_watts", lambda s: 5.0)
    calls = []

    def burst():
        calls.append(files[0].read_text())
        if fail_after and len(calls) == fail_after:
            raise KeyboardInterrupt
        return 1.0
    monkeypatch.setattr(speed, "burst_ms", burst)
    return files, calls


def test_the_energy_preference_is_put_back(monkeypatch, tmp_path):
    files, calls = epp_pc(monkeypatch, tmp_path)
    out = speed.compare_epp([])
    assert calls == ["performance", "balance_performance"] * 3 and out["put_back"]
    assert [f.read_text() for f in files] == ["balance_performance", "power"]


def test_also_after_ctrl_c(monkeypatch, tmp_path):
    files, _ = epp_pc(monkeypatch, tmp_path, fail_after=2)
    with pytest.raises(KeyboardInterrupt):
        speed.compare_epp([])
    assert [f.read_text() for f in files] == ["balance_performance", "power"]


def test_counters_a_pc_does_not_have_are_none():
    text = "# started\n\n12.5,msec,task-clock,1,100.00,0.9,CPUs utilized\n<not supported>,,cycles,0,100.00,,\n"
    assert speed.parse_stat(text) == {"task-clock": 12.5, "cycles": None}


# ------------------------------------------------------- honest verdicts

def test_mann_whitney_against_known_values():
    # complete separation of 7 and 7: 2 / C(14,7); of 3 and 3: 0.1
    assert ab.mann_whitney(range(7), range(10, 17)) == pytest.approx(2 / 3432)
    assert ab.mann_whitney([1, 2, 3], [4, 5, 6]) == pytest.approx(0.1)
    assert ab.mann_whitney([1, 4, 5, 8], [2, 3, 6, 7]) == pytest.approx(1.0)
    assert ab.mann_whitney([5] * 8, [5] * 8) == 1.0


SLOW = [100.0, 100.4, 99.8, 100.2, 99.9, 100.1, 100.3, 99.7]


def side(share):
    return [v * share + i / 1000 for i, v in enumerate(SLOW)]


def test_verdicts_follow_the_rules():
    say = lambda b, **k: ab.verdict(SLOW, b, "less", "cpu", **k)["verdict"]
    assert say(side(0.90)) == "WON"
    assert say(side(0.98)) == "LEVEL"            # real, but under 3 %
    assert say(side(1.10)) == "LOST"
    assert say(side(1.0)) == "LEVEL"
    assert say(side(0.90)[:6]) == "NOT ENOUGH RUNS"
    assert say(side(0.90), worse_at_rest=["memory +9 %"]).startswith("LOST (memory")
    assert say([90, 95, 85, 99, 80, 91, 94, 86]).startswith("TOO NOISY")
    assert ab.verdict(SLOW, side(1.10), "more", "cpu")["verdict"] == "WON"


def start(system, when, share, memory=1000.0):
    return (when, "a" if system == "CachyOS" else "b", {
        "about": {"virtual_machine": False, "cpu": "x", "ram_mib": 16000}, "rest": {"memory_mib": memory, "watts": 5.0},
        "passes": [{"isolation/pipe": {"value": v, "better": "less", "kind": "cpu"}}
                   for v in [999.0] + [100 * share + i / 10 + when / 1e6 for i in range(4)]]})


def test_the_first_pass_of_each_start_does_not_count():
    text = ab.report([start("CachyOS", 0, 1), start("Raye", 100, 0.9), start("CachyOS", 200, 1), start("Raye", 300, 0.9)],
                     "CachyOS", "Raye")
    assert "runs 8 / 8 | WON |" in text and "999" not in text
    assert "another day" in text and "in turn" not in text


def test_starts_not_in_turn_and_heavier_memory_are_said():
    text = ab.report([start("CachyOS", 0, 1), start("CachyOS", 100, 1), start("Raye", 200, 0.9, 1100.0), start("Raye", 300, 0.9, 1100.0)],
                     "CachyOS", "Raye")
    assert "AABB" in text and "LOST (memory_mib at rest +10 %)" in text


def test_mangohud_logs_give_the_lows(tmp_path):
    log = tmp_path / "m.csv"
    log.write_text("os,cpu\nx,y\nfps,frametime,cpu_load\n" + "100,10,5\n" * 990 + "20,50,5\n" * 10)
    out = ab.frame_times(str(log))
    assert out["low1_fps"] == pytest.approx(20) and out["p99_ms"] == 50 and 95 < out["fps"] < 97


# ------------------------------------------------ one file for elsewhere

def test_the_exported_file_runs_alone(tmp_path):
    here = tmp_path / "lib"
    here.mkdir()
    for name in ("profile_diff.sh", "run_ab.sh"):
        (here / name).write_bytes((BASE / name).read_bytes())
    (here / "raye-speed-core").write_bytes(b"\x7fELF")
    one = tmp_path / "raye-speed.pyz"
    subprocess.run(["sh", str(here / "profile_diff.sh"), "--export", str(one)], check=True)
    for extra, word in ((["--help"], "--compare"), (["ab", "--help"], "verdict")):
        out = subprocess.run([sys.executable, "-I", str(one), *extra], capture_output=True, text=True, cwd="/")
        assert out.returncode == 0 and word in out.stdout, out.stderr


def test_the_boot_chain_keeps_the_names_of_the_system(monkeypatch):
    chain = "graphical.target @2.9s\n  `-systemd-logind.service @2.8s +18ms\n    `-home-marie.mount @2s"
    monkeypatch.setattr(speed, "run", lambda cmd, *a, **k: chain if "critical-chain" in cmd else "")
    monkeypatch.setattr(speed.os.path, "exists", lambda path: path.endswith("/systemd-logind.service"))
    text = speed.boot()
    assert "`-systemd-logind.service @2.8s" in text and "`-<disk>.mount" in text and "marie" not in text


@pytest.mark.parametrize("stopped", [False, True])
def test_the_profiling_limit_of_the_kernel_is_put_back(tmp_path, monkeypatch, stopped):
    limit = tmp_path / "rate"
    limit.write_text("100000")

    def lowers(*_):
        limit.write_text("2000")            # the kernel does this by itself
        if stopped:
            raise KeyboardInterrupt
        return {}, {}
    monkeypatch.setattr(speed, "SAMPLE_RATE", str(limit), raising=False)
    monkeypatch.setattr(speed, "measure", lowers)
    monkeypatch.setattr(speed, "compare_epp", lambda missing: None)
    monkeypatch.setattr(speed, "empty_cache_when_asked", lambda: None)
    monkeypatch.setattr(speed.sys, "argv", ["raye-speed-test", "--root-part", "1"])
    assert speed.main() == (130 if stopped else None)      # and no error dump on the screen
    assert limit.read_text() == "100000"
