# Raye Linux 3.0 Performance Benchmark Checklist

Use this checklist to collect honest, repeatable before-and-after numbers on the
same physical machine (never a VM for published numbers) to verify Raye Linux
3.0 system-level optimizations across CPU, memory, disk, latency, and gaming
frame pacing.

---

## 1. Test Rig Preconditions (Same For Every Run)

- [ ] **Mains power** connected (laptop plugged in; desktop on AC).
- [ ] **Power mode fixed** (`Balanced` for desktop/idle benchmarks; `Performance` or Game Mode for gaming benchmarks — record which one).
- [ ] **5-minute settle** after cold boot and login with no background apps, browsers, or downloads open.
- [ ] **Same BIOS/UEFI firmware settings** (XMP/EXPO, power limits, Secure Boot state unchanged).
- [ ] **Benchmark tools installed** (only on the test rig, never baked into the ISO):
  ```sh
  sudo apt install rt-tests stress-ng fio hyperfine build-essential zstd mangohud
  ```

---

## 2. Before / After Protocol on Raye Linux

### Phase A — Baseline (`before`)
Before enabling `amd64v3` and the Raye 3.0 tuning profile:
```sh
cd /home/techoraye/raye/iso/tools/bench
./raye-perf-bench --label raye-before --runs 3
sudo ./raye-bench --suites latency --runs 3 --out ~/raye-bench-results/raye-before-latency.json --text
```

### Phase B — Apply Raye 3.0 Optimizations (`after`)
1. Enable `amd64v3` packages on x86-64-v3 CPUs:
   ```sh
   sudo /usr/libexec/raye-apt-v3 enable --yes
   sudo apt update && sudo apt upgrade
   ```
2. Verify kernel, scheduler, I/O, and sysctl profile:
   ```sh
   uname -r
   raye-scx-mode status
   sysctl vm.swappiness vm.dirty_bytes vm.dirty_background_bytes vm.vfs_cache_pressure kernel.nmi_watchdog net.ipv4.tcp_congestion_control
   cat /sys/block/*/queue/scheduler
   ```
3. Reboot cleanly, settle 5 minutes, and run the exact same pass:
   ```sh
   cd /home/techoraye/raye/iso/tools/bench
   ./raye-perf-bench --label raye-after --runs 3
   sudo ./raye-bench --suites latency --runs 3 --out ~/raye-bench-results/raye-after-latency.json --text
   ```
4. Compare before vs after:
   ```sh
   ./raye-perf-bench --compare ~/raye-bench-results/raye-before.json ~/raye-bench-results/raye-after.json
   ./raye-perf-bench --compare ~/raye-bench-results/raye-before-latency.json ~/raye-bench-results/raye-after-latency.json
   ```

---

## 3. Gaming 1% & 0.1% Lows (Kernel BORE vs `scx_lavd` Gaming Mode)

Use a fixed repeatable in-game benchmark or 60-second walk with identical game
settings, Proton version, and Mesa/driver version.

Steam launch options:
```sh
MANGOHUD_CONFIG=autostart_log=10,log_duration=60,output_folder=$HOME/raye-bench-results/game-bore mangohud %command%
```

Run **3 passes** for each condition:
1. **Solo game** — kernel BORE default (`raye-scx-mode set bore`).
2. **Solo game** — `scx_lavd` Gaming mode (`raye-scx-mode set lavd-gaming`, or Game Mode with `scheduler=true`).
3. **Under background load** — launch `stress-ng --cpu $(( $(nproc) / 2 )) --timeout 120s` right before the scene for both BORE and `scx_lavd` Gaming mode.

Aggregate and compare MangoHud CSV logs:
```sh
./raye-bench --suites games \
  --mangohud-log ~/raye-bench-results/game-bore/run1.csv \
  --mangohud-log ~/raye-bench-results/game-bore/run2.csv \
  --mangohud-log ~/raye-bench-results/game-bore/run3.csv \
  --out ~/raye-bench-results/game-bore.json --text

./raye-bench --compare ~/raye-bench-results/game-bore.json ~/raye-bench-results/game-lavd.json
```

---

## 4. Results Summary Table (Fill In After Hardware Runs)

| Category | Metric | Raye Before (`amd64`) | Raye 3.0 (`amd64v3` + BORE) | Raye 3.0 (`scx_lavd` Gaming) | Verdict |
|---|---|---:|---:|---:|---|
| **CPU** | `throughput.compile_s` (lower better) | | | | |
| **CPU** | `throughput.cpu_ops_s` (higher better) | | | | |
| **CPU** | `throughput.matrix_ops_s` (higher better) | | | | |
| **CPU (v3)** | `throughput.zstd_mibs` (higher better) | | | | |
| **Memory** | `mem_bw.stream_ops_s` (higher better) | | | | |
| **Memory** | `mem_bw.memcpy_ops_s` (higher better) | | | | |
| **Memory** | `memory.used_mib` at idle (lower better) | | | | |
| **Disk** | `io.randread_4k_iops` / `p99_us` | | | | |
| **Disk** | `io.randwrite_4k_iops` / `p99_us` | | | | |
| **Disk** | `io.seqread_1m_mibs` / `seqwrite_1m_mibs` | | | | |
| **Latency** | `latency.idle_p99_us` / `loaded_p99_us` | | | | |
| **Gaming** | `games.avg_fps` (solo / loaded) | | | | |
| **Gaming** | `games.low1_fps` (1% low, solo / loaded) | | | | |
| **Gaming** | `games.low01_fps` (0.1% low, solo / loaded) | | | | |
