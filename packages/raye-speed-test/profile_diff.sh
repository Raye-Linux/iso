#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
''':'
command -v python3 >/dev/null || { echo "python3 is needed" >&2; exit 1; }
exec python3 -I "$0" "$@"
'''
"""Where does the time go on this PC? One command, one file to send back.

    raye-speed-test            the short run, 15 minutes at most
    raye-speed-test --long     seven repeats instead of three
    raye-speed-test --compare A.zip B.zip     two results side by side
    raye-speed-test --export FILE             one file for another Linux: python3 FILE

One system per run, on the same PC. Each workload is measured in two ways,
kept apart: "out_of_box" with the programs of the system (perf, stress-ng,
hackbench, zstd, xz), and "isolation" with one static program that is the same
everywhere (raye-speed-core), so that a difference comes from the kernel and
its settings. What is missing is left out and written in the report.

It asks for the password once: for perf's view of the kernel and to empty the
file cache before a cold start. The one setting it changes, the processor's
energy preference (EPP) on mains, is put back, also after Ctrl+C.
Nothing personal is written: file names outside /usr, disk and network names,
addresses, serial numbers and the names of the PC and the person stay out, and
the finished text is searched for them once more.
"""
import argparse
import collections
import concurrent.futures
import glob
import json
import os
import pwd
import random
import re
import select
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib

# this file, or the one file made by --export that holds it
SELF = os.path.realpath(__file__)
HERE = os.path.dirname(SELF)
if zipfile.is_zipfile(HERE):
    SELF = HERE
CORE = "raye-speed-core"
SAMPLE_RATE = "/proc/sys/kernel/perf_event_max_sample_rate"    # the kernel lowers it during a profile
LIMIT = 8 * 1000 * 1000          # Discord takes 8 MB
TEXT_LIMIT = 300 * 1000          # one text of the report
RUN_SECONDS = 4                  # one run of a stress-ng workload
CPUS = os.cpu_count() or 1
FRENCH = os.environ.get("LC_ALL", os.environ.get("LANG", "")).startswith("fr")
TEXTS = {
    "start": ("This takes about {0} minutes. Close your programs, plug in the charger and leave the PC alone.",
              "Cela prend environ {0} minutes. Fermez vos programmes, branchez le chargeur et ne touchez pas au PC."),
    "password": ("Your password is asked once, to look at the kernel too.",
                 "Votre mot de passe est demandé une fois, pour regarder aussi le noyau."),
    "noroot": ("No administrator rights: the kernel part is left out.",
               "Pas de droits d'administrateur : la partie noyau est laissée de côté."),
    "battery": ("This PC runs on its battery: plug in the charger and start again.",
                "Ce PC est sur batterie : branchez le chargeur et recommencez."),
    "windows": ("Windows will open and close by themselves now.",
                "Des fenêtres vont s'ouvrir et se fermer toutes seules."),
    "done": ("Done. Send this one file: {0}", "Terminé. Envoyez ce seul fichier : {0}"),
    "stopped": ("Stopped. Nothing was kept, the settings are back.",
                "Arrêté. Rien n'a été gardé, les réglages sont remis."),
}


def tell(key, *args):
    print(TEXTS[key][FRENCH].format(*args), flush=True)


def read(path, default=""):
    try:
        with open(path, errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def run(cmd, timeout=30, **kw):
    """Output of a command, "" when it is missing, fails to start or hangs."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout,
                              stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"}, **kw).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


# ------------------------------------------------------ nothing personal

NUMBERS = re.compile(
    r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b"      # UUID
    r"|\b(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\b"                      # MAC address
    r"|(?<![\w.:-])(?:\d{1,3}\.){3}\d{1,3}(?![\w.-])"                 # IPv4
    r"|(?<![\w:])(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}(?![\w:])"  # IPv6, long
    r"|(?<![\w:])(?:[0-9a-fA-F]{1,4}:)+(?::[0-9a-fA-F]{1,4})+(?![\w:])"  # IPv6, short
    r"|\b[0-9a-f]{32}\b")                                              # machine-id


def personal_words():
    """Names this PC knows that must not be in the report."""
    me = pwd.getpwuid(int(os.environ.get("SUDO_UID", os.getuid())))
    words = {me.pw_name, os.path.basename(me.pw_dir), socket.gethostname(), socket.gethostname().split(".")[0]}
    words |= set(re.split(r"[\s,]+", me.pw_gecos))
    words |= set(run(["lsblk", "-dno", "SERIAL"]).split())
    words |= {l.replace("\\:", ":") for l in run(["nmcli", "-t", "-f", "NAME", "connection", "show"]).splitlines()}
    words |= {l for l in run(["lsblk", "-no", "LABEL"]).splitlines()}
    plain = {"root", "raye", "linux", "user", "home", "boot", "data", "system", "desktop", "lo", "wired connection 1"}
    return {w.strip() for w in words if len(w.strip()) >= 3 and w.strip().lower() not in plain}


def clean(text, words=()):
    text = NUMBERS.sub("<number>", text)
    for word in sorted(words, key=len, reverse=True):
        text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(word) + r"(?![A-Za-z0-9])", "<name>", text, flags=re.I)
    return re.sub(r"/(?:home|media|run/media|mnt)/[^\s\"',:]+", "<personal file>", text)


def safe_path(path):
    """A file of the system by its name; of any other only the first folder."""
    if re.match(r"/(usr|lib|lib64|bin|sbin)(/|$)", path) and not path.startswith("/usr/local/"):
        return path
    if not path.startswith("/"):
        return "<relative>"
    return "/" + path.split("/")[1] + "/..."


def safe_unit(name):
    """A unit of the system by its name; disks, instances and own units not."""
    kind = name.rsplit(".", 1)[-1]
    if kind in ("mount", "automount", "device", "swap"):
        return "<disk>." + kind
    if "@" in name:
        name = name.split("@")[0] + "@." + kind
    known = any(os.path.exists(f"{d}/systemd/system/{name}") for d in ("/usr/lib", "/lib"))
    return name if known or kind in ("target", "slice") else "<own>." + kind


# --------------------------------------------------- settings of the PC

SHOWN_OPTIONS = re.compile(r"^(quiet|splash|loglevel|preempt|mitigations|transparent_hugepage|nowatchdog|nohz\w*|"
                           r"threadirqs|amd_pstate|intel_pstate|zswap\.\w+|nvidia[\w.-]*|amdgpu\.\w+|i915\.\w+)(=[\w.,:-]*)?$")
SHOWN_CONFIG = re.compile(r"^(?:# )?CONFIG_(?:HZ|PREEMPT|SCHED|UNWINDER|FRAME_POINTER|DEBUG_|SLUB|SLAB|LATENCYTOP|LOCK|"
                          r"PROVE|LTO|AUTOFDO|PROPELLER|CC_OPT|TRANSPARENT|LRU_GEN|HARDENED|FORTIFY|INIT_ON|RANDOMIZE|"
                          r"CPU_MITIG|CC_VERSION|NO_HZ|NTSYNC|IOSCHED|MQ_IOSCHED|KFENCE|UBSAN|CFI|MEMCG|PSI|TICK)\w*[ =]")


def about():
    osr = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', read("/etc/os-release"), re.M))
    info = read("/proc/cpuinfo")
    model = re.search(r"model name\s*: (.*)", info)
    memory = re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo"))
    packages = {}
    for deb, arch in (("libc6", "glibc"), ("zstd", "zstd"), ("xz-utils", "xz"), ("plasma-workspace", "plasma-workspace"),
                      ("kwin-wayland", "kwin"), ("mesa-vulkan-drivers", "mesa"), ("systemd", "systemd"),
                      ("raye-system", "raye-system"), ("libkf6coreaddons6", "kcoreaddons"), ("raye-files", "dolphin"),
                      ("konsole", "konsole"), ("gcc", "gcc"), ("libstdc++6", "gcc-libs"), ("libqt6core6t64", "qt6-base"),
                      ("fontconfig", "fontconfig")):
        version = run(["dpkg-query", "-W", "-f=${Version}", deb]) if shutil.which("dpkg-query") \
            else run(["pacman", "-Q", arch]).split(" ")[-1]
        packages[arch] = version.strip() or None
    return {
        "system": osr.get("PRETTY_NAME"), "kernel": os.uname().release, "built": os.uname().version,
        "cpu": model and model.group(1), "cpus": CPUS, "ram_mib": memory and int(memory.group(1)) // 1024,
        "firmware": read("/sys/class/dmi/id/bios_version") or None, "root_disk": root_disk(),
        "compiled_with": read("/proc/version").split("(", 2)[-1].split(") #")[0],
        "v3": "supported" in "".join(l for l in run(["/lib64/ld-linux-x86-64.so.2", "--help"]).splitlines() if "x86-64-v3" in l),
        "graphics": [l.split(": ", 1)[-1] for l in run(["lspci"]).splitlines() if re.search(r"VGA|3D|Display", l)],
        "virtual_machine": run(["systemd-detect-virt", "--vm"]).strip() not in ("none", ""),
        "power_mode": run(["powerprofilesctl", "get"]).strip() or None, "on_mains": on_mains(), "packages": packages,
    }


def root_disk():
    """Kind and model of the disk of the system, never its serial number."""
    parts = run(["findmnt", "-no", "SOURCE", "/"]).split("[")[0].strip()
    rows = [l.split(None, 2) for l in run(["lsblk", "-nso", "TYPE,ROTA,MODEL", parts]).splitlines()] if parts else []
    return next(({"spins": r[1] == "1", "model": r[2].strip() if len(r) > 2 else None}
                 for r in rows if r and r[0].endswith("disk")), None)


def on_mains(root="/sys/class/power_supply"):
    kinds = {d: read(d + "/type") for d in glob.glob(root + "/*")}
    batteries = [d for d, k in kinds.items() if k == "Battery" and read(d + "/scope") != "Device"]
    return not batteries or any(k in ("Mains", "USB") and read(d + "/online") == "1" for d, k in kinds.items())


def knobs():
    """Every active setting that can explain a difference."""
    out = {}
    for path in sorted(glob.glob("/proc/sys/vm/*") + glob.glob("/proc/sys/kernel/sched*") +
                       glob.glob("/proc/sys/kernel/*preempt*") + ["/proc/sys/kernel/split_lock_mitigate",
                       "/proc/sys/kernel/nmi_watchdog", "/proc/sys/net/ipv4/tcp_congestion_control",
                       "/proc/sys/net/core/default_qdisc"] +
                       glob.glob("/sys/kernel/mm/transparent_hugepage/*") +
                       glob.glob("/sys/kernel/mm/transparent_hugepage/hugepages-*/enabled") +
                       glob.glob("/sys/kernel/mm/transparent_hugepage/khugepaged/*") + glob.glob("/sys/kernel/mm/lru_gen/*") +
                       glob.glob("/sys/kernel/debug/sched/*") + glob.glob("/sys/kernel/sched_ext/state") +
                       glob.glob("/sys/block/*/queue/scheduler") + glob.glob("/sys/devices/system/cpu/vulnerabilities/*") +
                       glob.glob("/sys/devices/system/cpu/*_pstate/*")):
        if os.path.isfile(path) and not path.endswith("/debug/sched/debug"):
            out[path] = read(path, None)
    for name in ("scaling_driver", "scaling_governor", "energy_performance_preference"):
        values = collections.Counter(read(p) for p in glob.glob(f"/sys/devices/system/cpu/cpu*/cpufreq/{name}"))
        out["cpufreq/" + name] = dict(values)
    out["cmdline"] = [o if SHOWN_OPTIONS.match(o) else o.split("=")[0] + "=..." for o in read("/proc/cmdline").split()
                      if re.match(r"[\w.-]+(=|$)", o)]
    config = read(f"/boot/config-{os.uname().release}") or run(["zcat", "/proc/config.gz"])
    out["config"] = [l for l in config.splitlines() if SHOWN_CONFIG.match(l)]
    return out


def boot():
    lines = ["# systemd-analyze", run(["systemd-analyze"]).strip(), "", "# blame"]
    for line in run(["systemd-analyze", "blame", "--no-pager"]).splitlines()[:60]:
        took, _, unit = line.strip().rpartition(" ")
        lines.append(f"{took:>12} {safe_unit(unit)}")
    lines += ["", "# critical-chain"]
    for line in run(["systemd-analyze", "critical-chain", "--no-pager"]).splitlines():
        lines.append(re.sub(r"\w[\w:.@\\-]*\.(?:service|target|mount|automount|device|swap|socket|slice|timer|path|scope)\b",
                            lambda m: safe_unit(m.group()), line))
    return "\n".join(lines)


# --------------------------------------------------------- the workloads

def corpus(path):
    """48 MB of text, the same on every PC."""
    rng = random.Random(40)
    words = ["".join(rng.choices("etaoinshrdlucmfwyp", k=rng.randint(2, 10))) for _ in range(20000)]
    block = " ".join(rng.choices(words, k=1100000)).encode()[:6 << 20]
    with open(path, "wb") as f:
        for _ in range(8):
            f.write(block)


def workloads(text):
    """The programs of the system. name: (command, "s": smaller is better,
    "ops": larger is better, how to read the result)"""
    stress = lambda what: (["stress-ng", f"--{what}", str(CPUS), "--timeout", str(RUN_SECONDS), "--metrics-brief",
                            "--yaml", "/dev/stdout", "--quiet", "--temp-path", os.path.dirname(text)], "ops", "yaml")
    hack = ["hackbench", "-g", "8", "-l", "500"] if shutil.which("hackbench") \
        else ["perf", "bench", "sched", "messaging", "-g", "8", "-l", "500"]
    return {
        "hackbench": (hack, "s", "clock"), "pipe": stress("pipe"), "mmap": stress("mmap"), "page-faults": stress("fault"),
        "zstd": (["zstd", "-3", "-T0", "-q", "-c", text], "s", "clock"),
        "xz": (["xz", "-1", "-T0", "-c", text], "s", "clock"),
    }


def take_core(folder):
    """The static program, copied to a place where it can run; None without it."""
    target = os.path.join(folder, CORE)
    try:
        if SELF == HERE:
            with zipfile.ZipFile(SELF) as z, open(target, "wb") as f:
                f.write(z.read(CORE))
        else:
            shutil.copyfile(os.path.join(HERE, CORE), target)
    except (OSError, KeyError):
        return None
    os.chmod(target, 0o755)
    return target


def isolated(core, text):
    return {"hackbench": ([core, "hackbench"], "s", "line"), "pipe": ([core, "pipe"], "ops", "line"),
            "mmap": ([core, "mmap"], "ops", "line"), "page-faults": ([core, "fault"], "ops", "line"),
            "zstd": ([core, "zstd", text], "s", "line"), "xz": ([core, "xz", text], "s", "line")}


def parse_stat(text):
    """The counters of "perf stat -x,"; what the PC cannot count is None."""
    out = {}
    for line in text.splitlines():
        part = line.split(",")
        if len(part) > 2 and part[2]:
            try:
                out[part[2]] = float(part[0])
            except ValueError:
                out[part[2]] = None
    return out


def one_run(cmd, how, stat_file, use_perf):
    counted = ["perf", "stat", "-d", "-x,", "-o", stat_file, "--"] if use_perf else []
    start = time.monotonic()
    done = subprocess.run(counted + cmd, stdout=subprocess.DEVNULL if how == "clock" else subprocess.PIPE,
                          stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=120)
    took = time.monotonic() - start
    if done.returncode != 0:
        raise RuntimeError(f"{cmd[0]} ended with {done.returncode}")
    if how != "clock":
        found = re.search(rb"bogo-ops-per-second-real-time: ([\d.]+)" if how == "yaml" else rb"^([\d.]+)$", done.stdout, re.M)
        if not found:
            raise RuntimeError(f"{os.path.basename(cmd[0])} gave no number")
        took = float(found.group(1))
    return took, parse_stat(read(stat_file)) if use_perf else {}


def perf_works(folder):
    """perf stat and what it may see; None when there is no perf."""
    if not shutil.which("perf"):
        return None
    probe = os.path.join(folder, "probe")
    subprocess.run(["perf", "stat", "-e", "cycles,cycles:k", "-x,", "-o", probe, "--", "true"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    seen = parse_stat(read(probe))
    return {"counters": any(seen.values()), "kernel": bool(seen.get("cycles:k"))}


def rounds_of(jobs, folder, runs, perf, say, missing):
    """Each workload once to warm up, then `runs` times."""
    out, stat = {}, os.path.join(folder, "stat")
    for name, (cmd, unit, how) in jobs.items():
        if not shutil.which(cmd[0]):
            missing.append(f"{cmd[0]}: not installed, {name} left out")
            continue
        say(name)
        try:
            one_run(cmd, how, stat, False)
            rounds = [one_run(cmd, how, stat, perf) for _ in range(runs)]
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
            missing.append(f"{name}: {error}")
            continue
        counters = {k: statistics.median(v) for k in rounds[0][1]
                    if None not in (v := [r[1].get(k) for r in rounds])}
        out[name] = {"unit": unit, "values": [round(r[0], 4) for r in rounds],
                     "median": round(statistics.median(r[0] for r in rounds), 4), "perf_stat": counters}
    return out


def measure(folder, runs, say, missing, profile=True):
    """Both modes, and a profile of each workload of the system."""
    text = os.path.join(folder, "text")
    corpus(text)
    perf = perf_works(folder)
    if perf is None:
        missing.append("perf: not installed, no profiles")
    elif not perf["kernel"]:
        missing.append("perf cannot count in the kernel (no rights, or a virtual machine without counters)")
    jobs, core = workloads(text), take_core(folder)
    results = {"out_of_box": rounds_of(jobs, folder, runs, bool(perf), say, missing), "isolation": {}}
    if core:
        results["isolation"] = rounds_of(isolated(core, text), folder, runs, bool(perf), lambda n: say(n + " (same program everywhere)"),
                                         missing)
    else:
        missing.append(CORE + ": not there, no isolation mode")
    if not (perf and profile):
        return results, {}
    records = {}
    for name in results["out_of_box"]:
        records[name] = os.path.join(folder, name + ".data")
        subprocess.run(["perf", "record", "-q", "-e", "cycles" if perf["counters"] else "cpu-clock", "-F", "199", "-g",
                        "--call-graph", "dwarf,4096", "-o", records[name], "--", *jobs[name][0]],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    say("reports")
    return results, profiles(records, missing)


def profiles(records, missing):
    """Two texts for each profile: the functions, and who calls the big ones.
    The raw profile holds names and arguments: it is never kept."""
    common = ["--stdio", "--no-inline", "--no-children", "-s", "dso,sym"]
    jobs = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, CPUS)) as pool:
        for name, data in records.items():
            jobs[name] = [pool.submit(run, ["perf", "report", "-i", data, *common, *extra], 100) for extra in
                          (["-g", "none", "--percent-limit", "0.3"], ["-g", "caller,0.5,callee,function,percent",
                                                                      "--percent-limit", "3", "--max-stack", "24"])]
    out = {}
    for name, (flat, calls) in jobs.items():
        text = "\n".join(l.rstrip() for part in (flat.result(), "\n==== callers ====", calls.result())
                         for l in part.splitlines() if l.strip() and not l.startswith("#"))
        if not flat.result().strip():
            missing.append(f"{name}: perf report gave nothing in time")
        out[name] = text
    return out


# ------------------------------------------------ energy preference (EPP)

def set_epp(values):
    for path, value in values.items():
        with open(path, "w") as f:
            f.write(value)


def package_watts(seconds):
    meter = "/sys/class/powercap/intel-rapl:0/energy_uj"
    before = read(meter)
    time.sleep(seconds)
    after = read(meter)
    return round((int(after) - int(before)) / seconds / 1e6, 2) if before and after and int(after) >= int(before) else None


def burst_ms():
    """A short piece of work after a short rest, like a click: median of 60."""
    block, took = os.urandom(1 << 17) * 2, []
    for _ in range(60):
        time.sleep(0.02)
        start = time.perf_counter()
        zlib.compress(block, 1)
        took.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(took), 3)


def compare_epp(missing, rounds=3):
    """Raye asks for full speed on mains (EPP). Is it worth its power?"""
    files = glob.glob("/sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference")
    before = {f: read(f) for f in files}
    governors = {read(f) for f in glob.glob("/sys/devices/system/cpu/cpu*/cpufreq/scaling_governor")}
    if not files or os.geteuid() != 0 or not on_mains() or "performance" in governors:
        missing.append("EPP comparison: not possible on this PC now")
        return None
    out = {"before": sorted(set(before.values())), "rows": []}
    try:
        for _ in range(rounds):
            for value in ("performance", "balance_performance"):
                set_epp(dict.fromkeys(files, value))
                time.sleep(2)
                out["rows"].append({"epp": value, "idle_watts": package_watts(8), "burst_ms": burst_ms()})
    except OSError as error:
        missing.append(f"EPP comparison: {error.strerror}")
    finally:
        set_epp(before)
    out["put_back"] = {f: read(f) for f in files} == before
    return out


# --------------------------------------------------------- program starts

APPS = {        # label: (commands, the first one installed is used; parts of the window's class)
    "files": (("dolphin",), ("dolphin", "files")),
    "settings": (("raye-settings", "systemsettings"), ("settings",)),
    "terminal": (("konsole",), ("konsole",)),
}
KWIN_NAME = "raye-speed-test"
KWIN_SCRIPT = """workspace.windowAdded.connect(function (w) {
    if (w && (w.normalWindow || w.dialog)) print("%s " + Date.now() + " " + String(w.resourceClass));
});""" % KWIN_NAME


class Windows:
    """Hears from KWin when a window appears (a script for the time of the test)."""

    def __init__(self, folder):
        path = os.path.join(folder, "windows.js")
        with open(path, "w") as f:
            f.write(KWIN_SCRIPT)
        self.call("unloadScript", "s", KWIN_NAME)
        self.call("loadScript", "ss", path, KWIN_NAME)
        self.call("start")
        self.journal = subprocess.Popen(["journalctl", "--user", "-f", "-n", "0", "-o", "cat"], stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL)
        os.set_blocking(self.journal.stdout.fileno(), False)

    @staticmethod
    def call(method, sig="", *args):
        run(["busctl", "--user", "call", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", method]
            + ([sig] if sig else []) + list(args), 10)

    def wait(self, start, parts, timeout):
        """Seconds from start to the window, None when it does not come."""
        text, end = "", time.time() + timeout
        while time.time() < end:
            select.select([self.journal.stdout], [], [], 0.5)
            text += (self.journal.stdout.read() or b"").decode(errors="replace")
            for when, kind in re.findall(re.escape(KWIN_NAME) + r" (\d+) (\S+)\n", text):
                if int(when) / 1000 >= start and any(p in kind.lower() for p in parts):
                    return round(int(when) / 1000 - start, 3)
        return None

    def close(self):
        self.call("unloadScript", "s", KWIN_NAME)
        self.journal.terminate()


CALL = re.compile(r"^\d+ +[\d.]+ (?:<\.\.\. )?(\w+)(?:\(| resumed>)(.*?)(?:= (-?\d+|\?)( E\w+)?.*?)?<([\d.]+)>$")


def trace_summary(path):
    """What a start asked of the kernel: counts, time, slowest calls."""
    calls, slow, folders, not_found = {}, [], collections.Counter(), 0
    try:
        lines = open(path, errors="replace")
    except OSError:
        return None
    with lines:
        for line in lines:
            m = CALL.match(line)
            if not m:
                continue
            name, args, _, error, took = m.groups()
            count, total = calls.get(name, (0, 0.0))
            calls[name] = (count + 1, total + float(took))
            file = re.search(r'"([^"]*)"', args)
            where = safe_path(file.group(1)) if file and file.group(1).startswith("/") else ""
            not_found += error == " ENOENT"
            if where and name in ("openat", "open", "stat", "newfstatat", "access", "readlink", "execve"):
                folders["/".join(where.split("/")[:5])] += 1
            slow.append((float(took), name, where))
            if len(slow) > 4000:
                slow = sorted(slow, reverse=True)[:60]
    waits = {"futex", "poll", "ppoll", "epoll_wait", "epoll_pwait2", "select", "pselect6", "wait4", "clock_nanosleep",
             "restart_syscall", "rt_sigtimedwait", "waitid"}
    work = sorted((s for s in slow if s[1] not in waits), reverse=True)[:40]
    return {"calls": {n: [c, round(t, 4)] for n, (c, t) in sorted(calls.items(), key=lambda i: -i[1][1])},
            "not_found": not_found, "folders": folders.most_common(40), "slowest": work}


def stop(process):
    for sig, patience in ((signal.SIGTERM, 5), (signal.SIGKILL, 5)):
        try:
            os.killpg(process.pid, sig)
            process.wait(patience)
            return
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


def program_starts(folder, runs, drop, missing, traces=True):
    """Cold and warm starts, timed, then once each under strace."""
    out, windows = {}, Windows(folder)
    traced = traces and shutil.which("strace")
    if traces and not traced:
        missing.append("strace: not installed, starts are only timed")
    if not drop:
        missing.append("no administrator rights: no cold starts")
    try:
        for label, (commands, parts) in APPS.items():
            command = next((c for c in commands if shutil.which(c)), None)
            if not command:
                missing.append(f"{label}: not installed")
                continue
            # a terminal runs this test: another one still is a new process
            open_before = bool(run(["pgrep", "-u", str(os.getuid()), "-x", command[:15]]).strip())
            if open_before and label != "terminal":
                missing.append(f"{label}: was open already, close it and run the test again")
                continue
            plan = ([("cold", False)] * 2 if drop else []) + [("warm", False)] * runs
            plan += [(k, True) for k in (("cold", "warm") if drop else ("warm",)) if traced]
            result = out[label] = {"command": command, "open_before": open_before, "cold": [], "warm": [], "strace": {}}
            for kind, trace in plan:
                if kind == "cold":
                    drop()
                log = os.path.join(folder, "strace.log")
                before = ["strace", "-f", "-T", "-ttt", "-s", "0", "-o", log] if trace else []
                start = time.time()
                process = subprocess.Popen(before + [command], start_new_session=True, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=folder)
                try:
                    took = windows.wait(start, parts, 60)
                    time.sleep(1.5)
                finally:
                    stop(process)
                if trace:
                    result["strace"][kind] = {"window_s": took, **(trace_summary(log) or {})}
                else:
                    result[kind].append(took)
                time.sleep(1)
    finally:
        windows.close()
    return out


# ------------------------------------------------- the administrator part

def root_part(runs):
    """Runs under sudo: answers on stdout, one JSON line each; then empties
    the file cache each time it reads "drop"."""
    def answer(**what):
        print(json.dumps(what), flush=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    missing, rate = [], read(SAMPLE_RATE)
    try:
        with tempfile.TemporaryDirectory(prefix="raye-speed-", dir="/var/tmp") as folder:
            results, texts = measure(folder, runs, lambda name: answer(say=name), missing)
            answer(say="EPP")
            epp = compare_epp(missing)
    finally:
        if rate and read(SAMPLE_RATE) != rate:
            with open(SAMPLE_RATE, "w") as f:
                f.write(rate)
    answer(work=results, profiles=texts, epp=epp, knobs=knobs(), words=sorted(personal_words()), missing=missing)
    empty_cache_when_asked()


def empty_cache_when_asked():
    """Reads "drop" on stdin: empties the file cache, says when it is done."""
    for line in sys.stdin:
        if line.strip() != "drop":
            break
        os.sync()
        with open("/proc/sys/vm/drop_caches", "w") as f:
            f.write("3")
        print(json.dumps({"dropped": True}), flush=True)


class Root:
    """The administrator part, started once."""
    arguments = "--root-part"

    def __init__(self, runs=1):
        self.process = subprocess.Popen(["sudo", "python3", "-I", SELF, self.arguments, str(runs)],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def result(self):
        for line in self.process.stdout:
            what = json.loads(line)
            if "say" not in what:
                return what
            print("  " + what["say"], flush=True)
        return None

    def drop(self):
        self.process.stdin.write("drop\n")
        self.process.stdin.flush()
        self.process.stdout.readline()

    def close(self):
        if self.process.stdin and not self.process.stdin.closed:
            self.process.stdin.close()
        self.process.wait()


class Drop(Root):
    """Only the emptying of the file cache."""
    arguments = "--drop-part"


# -------------------------------------------------------------- the report

def desktop_folder():
    folder = run(["xdg-user-dir", "DESKTOP"]).strip()
    return folder if folder and os.path.isdir(folder) else os.path.expanduser("~")


def pack(report, words, folder):
    """The one file: every text cleaned, and never larger than Discord takes."""
    name = os.path.join(folder, time.strftime("raye-speed-%Y%m%d-%H%M.zip"))
    room = TEXT_LIMIT
    while True:
        with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for file, content in report.items():
                text = content if isinstance(content, str) else json.dumps(content, indent=1)
                text = clean(text, words)
                # half a JSON file cannot be read: only plain texts are cut
                z.writestr("raye-speed/" + file, text[:room] if file.endswith(".txt") else text)
        if os.path.getsize(name) <= LIMIT or room < 1000:
            return name
        room //= 2


def compare(a, b):
    """Two results side by side: the numbers, then the settings that differ."""
    def load(path, file):
        with zipfile.ZipFile(path) as z:
            return json.loads(z.read("raye-speed/" + file))
    print(f"{'':24}{load(a, 'about.json')['system']:>24}{load(b, 'about.json')['system']:>24}")
    work = [load(p, "work.json") for p in (a, b)]
    for mode in ("out_of_box", "isolation"):
        print("-- " + mode)
        for name in [n for n in work[0][mode] if n in work[1][mode]]:
            x, y = (w[mode][name]["median"] for w in work)
            print(f"{name + ' (' + work[0][mode][name]['unit'] + ')':24}{x:>24}{y:>24}  {100 * (y - x) / x:+.1f} %")
    apps = [load(p, "apps.json") for p in (a, b)]
    for name in apps[0].keys() & apps[1].keys():
        for kind in ("cold", "warm"):
            x, y = ([t for t in s[name][kind] if t] for s in apps)
            if x and y:
                print(f"{name + ' ' + kind + ' (s)':24}{statistics.median(x):>24}{statistics.median(y):>24}")
    settings = [load(p, "knobs.json") for p in (a, b)]
    config = [set(s.pop("config")) for s in settings]
    for name in sorted(settings[0].keys() | settings[1].keys()):
        x, y = (s.get(name) for s in settings)
        if x != y:
            print(f"{name}\n    {x}\n    {y}")
    for line in sorted(config[0] ^ config[1]):
        print(("< " if line in config[0] else "> ") + line)


def export(path):
    """This test, run_ab and the static program in one file for another Linux."""
    with open(path, "wb") as f:
        f.write(b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            for name, inside in (("profile_diff.sh", "__main__.py"), ("run_ab.sh", "run_ab.py"), (CORE, CORE)):
                z.write(os.path.join(HERE, name), inside)
    os.chmod(path, 0o755)


def main():
    if SELF == HERE and sys.argv[1:2] == ["ab"]:
        sys.path.insert(0, SELF)
        import run_ab
        return run_ab.main(sys.argv[2:])
    parser = argparse.ArgumentParser(description="Where does the time go on this PC?")
    parser.add_argument("--long", action="store_true", help="seven repeats instead of three")
    parser.add_argument("--compare", nargs=2, metavar=("A.zip", "B.zip"))
    parser.add_argument("--export", metavar="FILE", help="one file for another Linux (python3 FILE)")
    parser.add_argument("--root-part", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--drop-part", type=int, help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.drop_part or options.root_part:
        try:
            return root_part(options.root_part) if options.root_part else empty_cache_when_asked()
        except KeyboardInterrupt:       # the part that talks to the person says it
            return 130
    if options.compare:
        return compare(*options.compare)
    if options.export:
        return export(options.export)
    if os.geteuid() == 0:
        sys.exit("Run this as yourself, without sudo.")
    if not on_mains():
        tell("battery")
        return 1
    runs = 7 if options.long else 3
    tell("start", 15 if options.long else 10)
    tell("password")
    missing, root = [], None
    with tempfile.TemporaryDirectory(prefix="raye-speed-", dir="/var/tmp") as folder:
        try:
            root = Root(runs)
            done = root.result()
            if done is None:
                tell("noroot")
                root = None
                results, texts = measure(folder, runs, lambda n: print("  " + n, flush=True), missing)
                done = {"work": results, "profiles": texts, "epp": None, "knobs": knobs(), "words": [], "missing": []}
                missing.append("no administrator rights: perf saw no kernel, some settings are not readable")
            tell("windows")
            apps = program_starts(folder, runs, root.drop if root else None, missing)
        except KeyboardInterrupt:
            tell("stopped")
            return 130
        finally:
            if root:
                root.close()
        report = {"about.json": about(), "missing.txt": "\n".join(done["missing"] + missing) or "nothing",
                  "work.json": done["work"], "epp.json": done["epp"], "knobs.json": done["knobs"],
                  "apps.json": apps, "boot.txt": boot()}
        report.update({f"profile-{n}.txt": t for n, t in done["profiles"].items()})
        tell("done", pack(report, personal_words() | set(done["words"]), desktop_folder()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
