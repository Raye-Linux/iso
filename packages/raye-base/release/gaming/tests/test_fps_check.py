# SPDX-License-Identifier: GPL-3.0-or-later
"""raye-fps-check: frame times from a MangoHud log, what else ran in each
second, and a run that leaves nothing on afterwards."""
import importlib.machinery
import importlib.util
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TOOL = HERE / "raye-fps-check"
PATHS = HERE.parents[1] / "debian" / "raye-release-paths"

HEADER = ("os,cpu,gpu,ram,kernel,driver,cpuscheduler\n"
          "Raye,AMD,RX,16,7.3,mesa,lavd\n"
          "fps,frametime,cpu_load,gpu_load,elapsed\n")


def load():
    loader = importlib.machinery.SourceFileLoader("raye_fps_check", str(TOOL))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def mangohud_log(path, frames):
    """frames: frame times in ms; elapsed is written in ns like MangoHud."""
    rows, clock = [], 0.0
    for t in frames:
        clock += t
        rows.append(f"{1000 / t:.1f},{t},10,90,{int(clock * 1e6)}")
    path.write_text(HEADER + "\n".join(rows) + "\n")


def test_it_is_installed_as_a_command():
    line = next(l for l in PATHS.read_text().splitlines() if "release/gaming/raye-fps-check" in l)
    assert line.split()[-1] == "usr/bin/raye-fps-check"
    assert os.access(TOOL, os.X_OK)


def test_frame_times_and_their_moment_come_from_the_log(tmp_path):
    m = load()
    log = tmp_path / "Roblox_2026.csv"
    mangohud_log(log, [4.0, 4.0, 20.0])
    times, elapsed = m.read_mangohud(log)
    assert times == [4.0, 4.0, 20.0]
    assert [round(e, 3) for e in elapsed] == [0.004, 0.008, 0.028]


def test_lows_and_stutters():
    m = load()
    times = [3.0] * 990 + [12.0] * 10
    s = m.frame_stats(times)
    assert s["frames"] == 1000
    assert s["avg_fps"] == round(1000 * 1000 / (2970 + 120), 1)
    # the 99th percentile frame is one of the slow ones
    assert s["low1_fps"] == round(1000 / 12.0, 1)
    assert s["stutters"] == 10
    assert s["max_ms"] == 12.0
    assert m.frame_stats([]) is None


def test_stutters_are_grouped_by_the_second_they_happened():
    m = load()
    times = [5.0] * 300 + [40.0] + [5.0] * 300
    elapsed, clock = [], 0.0
    for t in times:
        clock += t / 1000
        elapsed.append(clock)
    assert m.stutter_seconds(times, elapsed) == {1: [40.0]}


def test_busiest_programs_leave_out_the_game():
    m = load()
    before = {1: ("kwin_wayland", 1, 100), 2: ("Roblox", 1, 100), 3: ("baloo_file", 1, 0)}
    after = {1: ("kwin_wayland", 1, 102), 2: ("Roblox", 1, 900), 3: ("baloo_file", 1, 30),
             4: ("python3", 1, 5)}
    top = m.busiest(before, after, skip={2})
    tick = 1000 // m.TICK
    assert top[0] == ("baloo_file", 30 * tick)
    assert all(name != "Roblox" for name, _ in top)
    # a process born in that second counts from zero
    assert ("python3", 5 * tick) in top


def test_the_game_is_every_process_under_what_was_started():
    m = load()
    stats = {10: ("Quadra", 1, 0), 11: ("rosemary", 10, 0), 12: ("WebKitWebProcess", 11, 0),
             20: ("plasmashell", 1, 0)}
    assert m.descendants(10, stats) == {10, 11, 12}


def test_system_state_is_read_from_sys(tmp_path):
    m = load()
    cpu = tmp_path / "devices/system/cpu"
    (cpu / "cpu0/cpufreq").mkdir(parents=True)
    (cpu / "cpu0/cpufreq/scaling_governor").write_text("performance\n")
    (cpu / "cpu0/cpufreq/energy_performance_preference").write_text("performance\n")
    (cpu / "cpu0/cpufreq/scaling_cur_freq").write_text("4200000\n")
    (cpu / "cpu1/cpufreq").mkdir(parents=True)
    (cpu / "cpu1/cpufreq/scaling_cur_freq").write_text("3800000\n")
    (tmp_path / "kernel/sched_ext/root").mkdir(parents=True)
    (tmp_path / "kernel/sched_ext/state").write_text("enabled\n")
    (tmp_path / "kernel/sched_ext/root/ops").write_text("lavd\n")
    assert m.cpu_policy(str(tmp_path))["governor"] == "performance"
    assert m.cpu_mhz(str(tmp_path)) == (4000, 4200)
    assert m.scx_state(str(tmp_path)) == "enabled lavd"
    (tmp_path / "kernel/sched_ext/state").write_text("disabled\n")
    (tmp_path / "kernel/sched_ext/root/ops").unlink()
    assert m.scx_state(str(tmp_path)) == "disabled"


def test_memory_and_disk_pressure(tmp_path):
    m = load()
    (tmp_path / "pressure").mkdir()
    (tmp_path / "pressure/io").write_text(
        "some avg10=3.25 avg60=1.00 avg300=0.20 total=1\nfull avg10=1.00 avg60=0 avg300=0 total=1\n")
    assert m.pressure("io", str(tmp_path)) == "3.25"
    assert m.pressure("memory", str(tmp_path)) == ""


def test_the_report_names_what_ran_in_a_stutter_second(tmp_path):
    m = load()
    log = tmp_path / "Roblox.csv"
    mangohud_log(log, [5.0] * 400 + [50.0] + [5.0] * 400)
    end = 1_800_000_000
    os.utime(log, (end, end))
    times, elapsed = m.read_mangohud(log)
    second = int(end - elapsed[-1]) + 2
    row = [str(second), 3000, 4500, "performance", "k10temp=70", "", "", "enabled lavd",
           "performance", "0.00", "4.10", "0.00", "on", "baloo_file:180ms"]
    stats = m.report(tmp_path, [row], ["MESA_SHADER_CACHE_MAX_SIZE=4G"], str(log))
    text = (tmp_path / "report.md").read_text()
    assert stats["stutters"] == 1
    assert "baloo_file:180ms" in text
    assert "MESA_SHADER_CACHE_MAX_SIZE=4G" in text


def test_no_frames_says_so(tmp_path):
    m = load()
    assert m.report(tmp_path, [], [], None) is None
    assert "No frames were logged" in (tmp_path / "report.md").read_text()


def test_quadra_gets_the_vulkan_layer_only(tmp_path, monkeypatch):
    # Rosemary may start on its own bundled C library: nothing is preloaded
    m = load()
    seen = {}

    class Game:
        pid = 999999

        def __init__(self, cmd, env, **kw):
            seen["cmd"], seen["env"] = cmd, env

        def poll(self):
            return 0
    monkeypatch.setattr(m.subprocess, "Popen", Game)
    monkeypatch.setattr(m.shutil, "which", lambda name: "/usr/bin/" + name if name == "mangohud" else None)
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    monkeypatch.delenv("LD_PRELOAD", raising=False)
    m.record(["/home/u/Quadra.AppImage"], 0.1, tmp_path / "run", quadra=True)
    assert seen["cmd"] == ["/home/u/Quadra.AppImage"]
    assert seen["env"]["MANGOHUD"] == "1"
    assert "LD_PRELOAD" not in seen["env"]
    config = seen["env"]["MANGOHUD_CONFIG"]
    assert "no_display" in config and "autostart_log=1" in config
    assert (tmp_path / "run" / "samples.tsv").read_text().startswith("time\t")
    # any other game goes through the mangohud wrapper, OpenGL included
    m.record(["glxgears"], 0.1, tmp_path / "run2")
    assert seen["cmd"] == ["mangohud", "glxgears"]


def test_nothing_is_left_forced_on():
    # MangoHud is set for the started game only, never for the session
    text = TOOL.read_text()
    assert "environment.d" not in text
    assert "/etc/environment" not in text


def test_info_runs_without_a_game(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path), PATH="/usr/bin:/bin")
    p = subprocess.run([str(TOOL), "--info"], env=env, capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    out = next((tmp_path / "raye-fps-check").iterdir()) / "system.txt"
    text = out.read_text()
    for part in ("## Kernel", "## Game scheduler", "## Quadra", "## Power"):
        assert part in text
