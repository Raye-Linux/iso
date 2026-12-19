#!/usr/bin/python3 -I
# SPDX-License-Identifier: GPL-3.0-or-later
"""Memory bandwidth and copy throughput with stress-ng (stream + memcpy).

Sensitive to RAM channels/timings, kernel page-fault overhead, and x86-64-v3
AVX2 vectorization in glibc. Needs stress-ng.
"""

import json
import os
import pathlib
import re
import sys
import tempfile

sys.dont_write_bytecode = True  # keep the tool folder clean
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common  # noqa: E402

NAME = "mem_bw"
PER_BOOT = False


def parse_stressng_yaml(text):
    """Bogo operations per second (real time), per stressor."""
    out, current = {}, None
    for line in (text or "").splitlines():
        m = re.match(r"\s*-\s*stressor:\s*(\S+)", line)
        if m:
            current = m.group(1).strip("'\"")
            continue
        m = re.match(r"\s*bogo-ops-per-second-real-time:\s*([\d.]+)", line)
        if m and current:
            out[current] = round(float(m.group(1)), 2)
    return out


def run_stressor(stressor, seconds, workdir):
    path = os.path.join(workdir, f"{stressor}.yaml")
    res = common.run(
        ["stress-ng", f"--{stressor}", "0", "--timeout", f"{seconds}s",
         "--metrics-brief", "--yaml", path],
        timeout=seconds + 60,
    )
    if res is None or res.returncode != 0 or not os.path.exists(path):
        return None
    with open(path) as f:
        return parse_stressng_yaml(f.read()).get(stressor)


def measure(opts=None):
    if not common.have("stress-ng"):
        raise RuntimeError("stress-ng is missing: sudo apt install stress-ng")
    quick = getattr(opts, "quick", False)
    seconds = 5 if quick else 15
    with tempfile.TemporaryDirectory(prefix="raye-bench-mem-") as d:
        return {
            "stream_ops_s": run_stressor("stream", seconds, d),
            "memcpy_ops_s": run_stressor("memcpy", seconds, d),
        }


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
