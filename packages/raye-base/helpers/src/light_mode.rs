// SPDX-License-Identifier: GPL-3.0-or-later
//! Light mode for PCs with little memory, the part of every start. systemd
//! runs it as system-generators/raye-light-mode and
//! user-generators/raye-light-mode, at each start, sign-in and reload, and
//! waits for it. What it decides, and the part of an account's first
//! sign-in, are described in /usr/libexec/raye-light-mode.
use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::{fs, io};

/// The same line as in raye-light-mode and in Settings (lowMemoryKiB).
const LOW_MEMORY_KIB: u64 = 4000 * 1024;
const VERY_LOW_MEMORY_KIB: u64 = 2560 * 1024;
const DROPIN: &str = "50-raye-light-mode.conf";

/// What each start waits for, by unit.
const SYSTEM_DROPINS: &[(&str, &str)] = &[
    // refreshed 2 min after boot otherwise; downloads and parses feeds
    ("raye-store-catalog.timer", "[Timer]\nOnBootSec=\nOnBootSec=20min\n"),
];
const USER_DROPINS: &[(&str, &str)] = &[
    // the Store's app updates: Persistent=true runs a missed day's update
    // right at sign-in
    ("raye-store-autoupdate.timer", "[Timer]\nPersistent=false\nOnStartupSec=30min\n"),
    // creates the Windows space (a Wine prefix) 2 min after sign-in otherwise
    ("raye-windows-prepare.timer", "[Timer]\nOnStartupSec=\nOnStartupSec=20min\n"),
];

/// Firefox's defaults on a PC with little memory, read by Firefox through
/// etc/firefox/defaults/pref/raye-low-memory.js, a link to this file in /run.
const FIREFOX_FILE: &str = "firefox-low-memory.js";
const FIREFOX_LOW: &[(&str, &str)] = &[
    // web content processes: 8 by default; site isolation still applies
    ("dom.ipc.processCount", "4"),
    // no spare content process kept ready for the next tab
    ("dom.ipc.processPrelaunch.enabled", "false"),
    // tabs left alone are unloaded when memory runs low, reloaded on click
    ("browser.tabs.unloadOnLowMemory", "true"),
    // the memory cache: 32 MB instead of a share of the RAM
    ("browser.cache.memory.capacity", "32768"),
    // no pages or connections opened ahead of a click
    ("network.prefetch-next", "false"),
    ("network.predictor.enabled", "false"),
    ("browser.urlbar.speculativeConnect.enabled", "false"),
];

/// 1 and 2 GB PCs: raye-mglru.conf's "never evict the last second" is
/// switched off for the start, by a file of the same name.
const MGLRU_FILE: &str = "raye-mglru.conf";

/// MemTotal, 0 when it cannot be read (then nothing is decided).
fn memory_kib(meminfo: &str) -> u64 {
    let total = |line: &str| line.strip_prefix("MemTotal:")?.split_whitespace().next()?.parse().ok();
    meminfo.lines().find_map(total).unwrap_or(0)
}

fn is_low(kib: u64) -> bool {
    kib > 0 && kib < LOW_MEMORY_KIB
}

/// Lighter defaults, or none at all.
fn firefox_prefs(kib: u64) -> String {
    let mut text = format!("// raye-light-mode, written at every start: {} MiB of memory\n", kib / 1024);
    if is_low(kib) {
        text.extend(FIREFOX_LOW.iter().map(|(name, value)| format!("pref(\"{name}\", {value});\n")));
    } else {
        text.push_str("// Firefox's own defaults on this PC\n");
    }
    text
}

fn write_in(folder: &Path, name: &str, text: &str) -> io::Result<()> {
    fs::create_dir_all(folder)?;
    fs::write(folder.join(name), text)
}

fn generate(system: bool, normal: &Path, kib: u64, run: &Path, tmpfiles: &Path) -> io::Result<()> {
    if system && kib > 0 {
        // a start without these files is a normal start: go on without
        let _ = write_in(run, FIREFOX_FILE, &firefox_prefs(kib));
        if kib < VERY_LOW_MEMORY_KIB {
            let text = format!(
                "# raye-light-mode: {} MiB of memory, kswapd must not kill to keep the last second\n\
                 w /sys/kernel/mm/lru_gen/min_ttl_ms - - - - 0\n",
                kib / 1024
            );
            let _ = write_in(tmpfiles, MGLRU_FILE, &text);
        }
    }
    if !is_low(kib) {
        return Ok(());
    }
    (if system { SYSTEM_DROPINS } else { USER_DROPINS }).iter().try_for_each(|(unit, text)| {
        let text = format!("# raye-light-mode: this PC has little memory\n{text}");
        write_in(&normal.join(format!("{unit}.d")), DROPIN, &text)
    })
}

/// `args` as systemd gives them: the program, then the normal, early and
/// late folders. Says nothing and never fails the start.
pub fn main(program: &Path, args: &[OsString]) -> ExitCode {
    let folder = program.parent().and_then(Path::file_name).unwrap_or_default();
    let path = |name: &str, default: &str| PathBuf::from(std::env::var_os(name).unwrap_or_else(|| default.into()));
    if let (true, Some(normal)) = (folder == "system-generators" || folder == "user-generators", args.first()) {
        let meminfo = fs::read_to_string(path("RAYE_MEMINFO", "/proc/meminfo")).unwrap_or_default();
        let _ = generate(
            folder == "system-generators",
            Path::new(normal),
            memory_kib(&meminfo),
            &path("RAYE_LIGHT_RUN", "/run/raye"),
            &path("RAYE_LIGHT_TMPFILES", "/run/tmpfiles.d"),
        );
    }
    ExitCode::SUCCESS
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unreadable_memory_decides_nothing() {
        for text in ["", "MemTotal:", "MemTotal: lots kB", "MemTotal: -5 kB", "MemFree: 5 kB"] {
            assert_eq!(memory_kib(text), 0, "{text}");
        }
        assert!(!is_low(0));
        assert_eq!(memory_kib("MemFree: 1 kB\nMemTotal:   2000000 kB\n"), 2_000_000);
    }
}
