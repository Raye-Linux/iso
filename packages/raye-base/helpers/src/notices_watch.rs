// SPDX-License-Identifier: GPL-3.0-or-later
//! Starts raye-notices when there is something for it to look at. Asked
//! every minute of a session: a disk that fills up tells nobody. Nearly every
//! look finds nothing, reads a few small files and counts one more.
//!
//! raye-notices keeps every decision and every word. Any doubt here starts
//! it: a new session, a notice already shown, the half-hourly look at the
//! drives, a disk or a battery near its limit, a network that wants a
//! sign-in, a file that is not as expected.
use crate::sys;
use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};
use std::time::Duration;
use std::{env, fs, thread};

/// The limits of raye-notices (test_notices_watch.py compares them).
const LOW_DISK_BYTES: u64 = 2 << 30;
const LOW_DISK_PERCENT: u64 = 5;
const HEALTH_EVERY_TICKS: u64 = 30;
/// NetworkManager's Connectivity: a page wants a sign-in.
const PORTAL: &str = "u 2";
/// The same from the file that 50-raye-connectivity writes.
const PORTAL_WORD: &str = "PORTAL";
const EVERY: Duration = Duration::from_secs(60);
/// UPower decides what "low" is, 20 % unless it was changed. Well above it.
const MAYBE_LOW_BATTERY: u32 = 40;

/// The number of looks so far, when the file says that this session goes on
/// and no notice is up. The file is as Python's json.dumps writes it.
fn quiet_ticks(state: &str, session: &str) -> Option<u64> {
    let rest = state.strip_prefix("{\"session\": \"")?.strip_prefix(session)?;
    rest.strip_prefix("\", \"tick\": ")?.strip_suffix(", \"shown\": []}")?.parse().ok()
}

fn quiet_state(session: &str, ticks: u64) -> String {
    format!("{{\"session\": \"{session}\", \"tick\": {ticks}, \"shown\": []}}")
}

fn disk_is_low(path: &Path) -> bool {
    // raye-notices leaves out what cannot be read
    sys::disk_space(path)
        .filter(|(_, total)| *total > 0)
        .is_some_and(|(free, total)| free < LOW_DISK_BYTES || free < total / 100 * LOW_DISK_PERCENT)
}

fn battery_may_be_low(root: &Path) -> bool {
    let supplies = fs::read_dir(root.join("sys/class/power_supply"));
    supplies.into_iter().flatten().flatten().any(|supply| {
        let read = |name: &str| fs::read_to_string(supply.path().join(name)).unwrap_or_default().trim().to_owned();
        // "Device": the battery of a mouse or a headset
        read("type") == "Battery"
            && read("scope") != "Device"
            && read("status") != "Charging"
            && read("status") != "Full"
            && read("capacity").parse().unwrap_or(0) <= MAYBE_LOW_BATTERY
    })
}

fn network_wants_sign_in(root: &Path) -> bool {
    if let Ok(state) = fs::read_to_string(root.join("run/raye/connectivity")) {
        return state.trim() == PORTAL_WORD;
    }
    // no change since the PC started, as far as we know: ask
    const NAME: &str = "org.freedesktop.NetworkManager";
    Command::new("busctl")
        .args(["--system", "--timeout=5", "get-property", NAME, "/org/freedesktop/NetworkManager", NAME, "Connectivity"])
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()
        .is_ok_and(|done| String::from_utf8_lossy(&done.stdout).trim() == PORTAL)
}

fn due() -> bool {
    let var = |name: &str| env::var_os(name).filter(|v| !v.is_empty());
    let home = PathBuf::from(var("HOME").unwrap_or_default());
    let root = PathBuf::from(var("RAYE_NOTICES_ROOT").unwrap_or_else(|| "/".into()));
    let file = var("XDG_RUNTIME_DIR").map_or_else(|| home.join(".cache"), PathBuf::from).join("raye-notices.json");
    let Ok(boot) = fs::read_to_string("/proc/sys/kernel/random/boot_id") else { return true };
    let session = format!("{}/{}", boot.trim(), env::var("XDG_SESSION_ID").unwrap_or_default());
    let state = fs::read_to_string(&file).unwrap_or_default();
    let Some(ticks) = quiet_ticks(&state, &session) else { return true };
    if ticks % HEALTH_EVERY_TICKS == 0
        || disk_is_low(&root)
        || disk_is_low(&home)
        || battery_may_be_low(&root)
        || network_wants_sign_in(&root)
    {
        return true;
    }
    let new = file.with_extension("json.new");
    fs::write(&new, quiet_state(&session, ticks + 1)).and_then(|()| fs::rename(&new, &file)).is_err()
}

fn start_raye_notices() {
    let started = Command::new("systemctl")
        .args(["--user", "--no-block", "start", "raye-notices.service"])
        .stdin(Stdio::null())
        .status();
    if !started.is_ok_and(|s| s.success()) {
        // the next minute tries again
        eprintln!("raye-notices-watch: raye-notices.service could not be started");
    }
}

/// `--once`: one look, exit 0 when raye-notices has to run, 1 when not.
pub fn main(args: &[OsString]) -> ExitCode {
    if args.first().is_some_and(|a| a == "--once") {
        return ExitCode::from(u8::from(!due()));
    }
    let every = env::var("RAYE_NOTICES_EVERY").ok().and_then(|s| s.parse().ok()).map_or(EVERY, Duration::from_millis);
    loop {
        thread::sleep(every);
        if due() {
            start_raye_notices();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_quiet_session_that_goes_on_is_counted() {
        assert_eq!(quiet_ticks(&quiet_state("b/3", 7), "b/3"), Some(7));
        for state in [
            "",
            "{not json",
            "{\"session\": \"b/3\", \"tick\": 7, \"shown\": [[\"disk\", \"d\", 1]]}",
            "{\"session\": \"b/3\", \"tick\": -7, \"shown\": []}",
            "{\"session\": \"b/33\", \"tick\": 7, \"shown\": []}",
        ] {
            assert_eq!(quiet_ticks(state, "b/3"), None, "{state}");
        }
    }
}
