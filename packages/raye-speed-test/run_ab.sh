#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
''':'
command -v python3 >/dev/null || { echo "python3 is needed" >&2; exit 1; }
exec python3 -I "$0" "$@"
'''
"""Is one system really faster than the other? Real PCs only.

    raye-speed-ab record                 on each system in turn: A, B, A, B
    raye-speed-ab verdict A B FILES...   the scorecard lines of B against A

One "record" is one start of the PC: it waits until the system is settled,
notes the memory and the power at rest, then makes five passes with a minute
of rest between them. The first pass warms up and does not count. Two starts
of each system, taken in turn, give eight passes: at least seven are needed.

The verdict: median, spread (IQR), Mann-Whitney U. WON only when p < 0.05, the
gain is 3 % or more, and memory and power at rest are at most 5 % worse. No
significant difference is LEVEL. Everything else is LOST. A result that moves
too much (CV) has to be measured again, and a WON has to come back on another
day before anybody says it in public.
"""
import argparse
import collections
import csv
import functools
import importlib.machinery
import importlib.util
import json
import math
import os
import shlex
import statistics
import subprocess
import sys
import tempfile
import time

SELF = os.path.realpath(__file__)
if os.path.isfile(os.path.dirname(SELF)):       # inside the one file made by --export
    import __main__ as speed
else:
    _loader = importlib.machinery.SourceFileLoader("profile_diff", os.path.join(os.path.dirname(SELF), "profile_diff.sh"))
    sys.dont_write_bytecode = True
    speed = importlib.util.module_from_spec(importlib.util.spec_from_loader("profile_diff", _loader))
    _loader.exec_module(speed)

PASSES, COOLDOWN, SETTLED = 5, 60, 300
NEEDED = 7
P_LIMIT, GAIN, REGRESS = 0.05, 3.0, 5.0
# how much a line may move (coefficient of variation, %); starts of programs
# are not in the owner's rule: 5 is ours
CV_LIMIT = {"cpu": 2.0, "gpu": 3.0, "start": 5.0, "rest": 5.0}


# ------------------------------------------------------------- statistics

@functools.lru_cache(maxsize=None)
def _ways(m, n, u):
    """In how many orders of m and n values the U statistic is u."""
    if u < 0:
        return 0
    if m == 0 or n == 0:
        return int(u == 0)
    return _ways(m - 1, n, u - n) + _ways(m, n - 1, u)


def mann_whitney(a, b):
    """Two-sided p: exact without ties, normal approximation with them."""
    m, n = len(a), len(b)
    u = sum((x > y) + 0.5 * (x == y) for x in a for y in b)
    values = collections.Counter(list(a) + list(b))
    if max(values.values()) == 1:
        low = int(min(u, m * n - u))
        return min(1.0, 2 * sum(_ways(m, n, k) for k in range(low + 1)) / math.comb(m + n, m))
    total = m + n
    ties = sum(t ** 3 - t for t in values.values()) / (total * (total - 1))
    spread = math.sqrt(m * n / 12 * (total + 1 - ties))
    if not spread:
        return 1.0
    return math.erfc(max(0.0, abs(u - m * n / 2) - 0.5) / spread / math.sqrt(2))


def cv(values):
    mean = statistics.mean(values)
    return 100 * statistics.stdev(values) / mean if len(values) > 1 and mean else 0.0


def iqr(values):
    low, _, high = statistics.quantiles(values, n=4, method="inclusive")
    return high - low


def gain(a, b, better):
    """How much better B is than A, in %."""
    if not a:
        return 0.0
    return 100 * ((b - a) if better == "more" else (a - b)) / a


def verdict(a, b, better, kind, worse_at_rest=()):
    """One line of the scorecard: B against A."""
    out = {"a": statistics.median(a) if a else None, "b": statistics.median(b) if b else None, "runs": (len(a), len(b))}
    if min(len(a), len(b)) < NEEDED:
        return {**out, "verdict": "NOT ENOUGH RUNS"}
    out.update(iqr=(iqr(a), iqr(b)), cv=(cv(a), cv(b)), p=mann_whitney(a, b), gain=gain(out["a"], out["b"], better))
    if max(out["cv"]) > CV_LIMIT[kind]:
        return {**out, "verdict": "TOO NOISY, MEASURE AGAIN"}
    if out["p"] >= P_LIMIT:
        return {**out, "verdict": "LEVEL"}
    if out["gain"] < GAIN:
        return {**out, "verdict": "LOST" if out["gain"] < 0 else "LEVEL"}
    return {**out, "verdict": "LOST (" + ", ".join(worse_at_rest) + ")" if worse_at_rest else "WON"}


# -------------------------------------------------------------- one start

def settle(say):
    """Five minutes after the start, so that nothing of it still runs."""
    left = SETTLED - float(speed.read("/proc/uptime", "0").split()[0])
    if left > 0:
        say(f"waiting {left:.0f} s until the system is settled")
        time.sleep(left)


def memory_used():
    values = dict(l.split(":") for l in speed.read("/proc/meminfo").splitlines())
    return round((int(values["MemTotal"].split()[0]) - int(values["MemAvailable"].split()[0])) / 1024, 1)


def frame_times(path):
    """Average, lows and the slowest frames of a MangoHud log."""
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    head = next(i for i, r in enumerate(rows) if "frametime" in r)
    column = rows[head].index("frametime")
    times = sorted(float(r[column]) for r in rows[head + 1:] if len(r) > column and r[column])
    worst = lambda share: statistics.mean(times[-max(1, int(len(times) * share)):])
    return {"fps": 1000 / statistics.mean(times), "low1_fps": 1000 / worst(0.01), "low01_fps": 1000 / worst(0.001),
            "p99_ms": times[min(len(times) - 1, int(len(times) * 0.99))]}


def extra(spec):
    """NAME|more or less|cpu or gpu|COMMAND|REGEX with the number in ( )"""
    name, better, kind, command, regex = spec.split("|", 4)
    if better not in ("more", "less") or kind not in ("cpu", "gpu"):
        raise ValueError(spec)
    return name, better, kind, shlex.split(command), regex


def run_extra(command, regex):
    import re
    done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=3600, stdin=subprocess.DEVNULL)
    found = re.search(regex, done.stdout + done.stderr)
    return float(found.group(1)) if found else None


def record(options):
    say = lambda text: print("  " + text, flush=True)
    if os.geteuid() == 0:
        sys.exit("Run this as yourself, without sudo.")
    if not speed.on_mains():
        speed.tell("battery")
        return 1
    extras = [extra(e) for e in options.extra]
    if subprocess.run(["sudo", "-v"]).returncode != 0:
        sys.exit("The password is needed for cold starts and the power at rest. Nothing was measured.")
    settle(say)
    missing, about = [], speed.about()
    result = {"about": about, "boot": speed.read("/proc/sys/kernel/random/boot_id")[:8], "started": time.time(),
              "knobs": speed.knobs(), "rest": {"memory_mib": memory_used()}, "passes": [], "missing": missing}
    watts = subprocess.run(["sudo", "python3", "-I", "-c", "import time\np='/sys/class/powercap/intel-rapl:0/energy_uj'\n"
                            "a=int(open(p).read());time.sleep(30);b=int(open(p).read());print((b-a)/30e6)"],
                           capture_output=True, text=True).stdout.strip()
    if watts and float(watts) > 0:
        result["rest"]["watts"] = round(float(watts), 2)
    root = speed.Drop()
    try:
        with tempfile.TemporaryDirectory(prefix="raye-speed-", dir="/var/tmp") as folder:
            for number in range(options.passes):
                say(f"pass {number + 1} of {options.passes}")
                work, _ = speed.measure(folder, 1, lambda n: None, missing, profile=False)
                lines = {f"{mode}/{n}": {"value": w["median"], "better": "less" if w["unit"] == "s" else "more", "kind": "cpu"}
                         for mode, names in work.items() for n, w in names.items()}
                apps = speed.program_starts(folder, 1, root.drop, missing, traces=False)
                for name, app in apps.items():
                    for kind in ("cold", "warm"):
                        took = [t for t in app[kind] if t]
                        if took:
                            lines[f"start/{name} {kind}"] = {"value": statistics.median(took), "better": "less", "kind": "start"}
                for name, better, kind, command, regex in extras:
                    value = run_extra(command, regex)
                    if value is None:
                        missing.append(f"{name}: no number found")
                    else:
                        lines[name] = {"value": value, "better": better, "kind": kind}
                result["passes"].append(lines)
                if number + 1 < options.passes:
                    time.sleep(COOLDOWN)
    finally:
        root.close()
    result["missing"] = sorted(set(missing))
    system = (about["system"] or "linux").split()[0].lower()
    path = os.path.join(speed.desktop_folder(), time.strftime(f"raye-ab-{system}-%Y%m%d-%H%M.json"))
    with open(path, "w") as f:
        f.write(speed.clean(json.dumps(result, indent=1), speed.personal_words()))
    speed.tell("done", path)
    return 0


# ------------------------------------------------------------- the verdict

def load(files, a, b):
    """The starts of both systems in the order they were made."""
    starts = []
    for path in files:
        with open(path) as f:
            start = json.load(f)
        system = (start["about"]["system"] or "").lower()
        side = "a" if a.lower() in system else "b" if b.lower() in system else None
        if side:
            starts.append((start["started"], side, start))
    return sorted(starts, key=lambda s: s[0])


def report(starts, a, b):
    lines, notes = [], []
    if any(s[2]["about"]["virtual_machine"] for s in starts):
        notes.append("VIRTUAL MACHINE: these numbers prove nothing, they only show where to look.")
    order = "".join(s[1] for s in starts)
    if "aa" in order or "bb" in order:
        notes.append("The systems were not taken in turn (A, B, A, B): " + order.upper())
    if len({(s[2]["about"]["cpu"], s[2]["about"]["ram_mib"] // 512) for s in starts}) > 1:
        notes.append("NOT THE SAME PC in all files.")
    rest = {side: collections.defaultdict(list) for side in "ab"}
    values = {side: collections.defaultdict(list) for side in "ab"}
    how = {}
    for _, side, start in starts:
        for name, value in start["rest"].items():
            rest[side][name].append(value)
        for lines_of in start["passes"][1:]:          # the first pass warms up
            for name, line in lines_of.items():
                values[side][name].append(line["value"])
                how[name] = (line["better"], line["kind"])
    worse = []
    for name in ("memory_mib", "watts"):
        if rest["a"][name] and rest["b"][name]:
            x, y = (statistics.median(rest[s][name]) for s in "ab")
            lines.append(f"| at rest: {name} | {x:g} | {y:g} | {-gain(x, y, 'less'):+.1f} % |  |  |")
            if -gain(x, y, "less") > REGRESS:
                worse.append(f"{name} at rest {-gain(x, y, 'less'):+.0f} %")
        else:
            notes.append(f"{name} at rest was not measured on both: no WON can be public before it is.")
    for name in sorted(how):
        v = verdict(values["a"][name], values["b"][name], *how[name], worse)
        number = lambda x: "none" if x is None else f"{x:.4g}"
        spread = f"IQR {v['iqr'][0]:.3g} / {v['iqr'][1]:.3g}, CV {v['cv'][0]:.1f} / {v['cv'][1]:.1f} %, p {v['p']:.4f}" if "p" in v else ""
        lines.append(f"| {name} | {number(v['a'])} | {number(v['b'])} | "
                     f"{format(v['gain'], '+.1f') + ' %' if 'gain' in v else ''} | {spread}, runs {v['runs'][0]} / {v['runs'][1]} | {v['verdict']} |")
    if len({time.strftime("%Y-%m-%d", time.localtime(s[0])) for s in starts}) < 2:
        notes.append("One day only: a WON has to come back on another day.")
    return "\n".join([f"| Line | {a} | {b} | Gain | Spread | Verdict |", "|---|---|---|---|---|---|", *lines, "", *notes])


def main(arguments=None):
    parser = argparse.ArgumentParser(prog="raye-speed-ab", description="Is one system really faster than the other?")
    todo = parser.add_subparsers(dest="todo", required=True)
    one = todo.add_parser("record", help="measure this system, once per start of the PC")
    one.add_argument("--passes", type=int, default=PASSES)
    one.add_argument("--extra", action="append", default=[], metavar="'NAME|more|gpu|COMMAND|REGEX'",
                     help="another benchmark, its number found by REGEX (Phoronix, Geekbench, GravityMark...)")
    two = todo.add_parser("verdict", help="the scorecard lines")
    two.add_argument("a")
    two.add_argument("b")
    two.add_argument("files", nargs="+")
    three = todo.add_parser("frames", help="numbers of one MangoHud log")
    three.add_argument("log")
    options = parser.parse_args(arguments)
    if options.todo == "record":
        return record(options)
    if options.todo == "frames":
        print(json.dumps(frame_times(options.log), indent=1))
        return 0
    print(report(load(options.files, options.a, options.b), options.a, options.b))
    return 0


if __name__ == "__main__":
    sys.exit(main())
