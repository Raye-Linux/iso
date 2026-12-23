// SPDX-License-Identifier: GPL-3.0-or-later
use crate::care::pc::Pc;
use crate::care::Check;
use std::fs;
use std::os::unix::fs::MetadataExt;

/// An install that was cut: the power went, the PC was turned off. Raye
/// Update knows how to finish it and never removes a part of the desktop.
pub const CUT: Check = Check {
    code: "RAYE-UPD-01",
    see: |pc| !install_runs(pc) && cut(pc),
    repair: Some(|pc, _| pc.run_apart("raye-care-packages", &["/usr/libexec/raye-update-rs", "repair"])),
    restore_point: |_| true,
    quiet: false,
};

fn cut(pc: &Pc) -> bool {
    let journal = fs::read_dir(pc.path("var/lib/dpkg/updates"));
    journal.is_ok_and(|mut files| files.next().is_some())
        || pc.run("dpkg-query", &["-W", "-f=${db:Status-Abbrev}\\n"], 60).is_some_and(|said| said.lines().any(half_way))
}

/// "ii " is installed, "rc " removed. The second letter of a package that
/// stopped half way: half installed, unpacked, half configured, waiting for
/// others. "dpkg --audit" also counts harmless faults of foreign packages.
fn half_way(state: &str) -> bool {
    let mut letters = state.chars().skip(1);
    letters.next().is_some_and(|c| "HUFWt".contains(c)) || letters.next() == Some('R')
}

/// Somebody holds the packages now, or the next start installs.
pub fn install_runs(pc: &Pc) -> bool {
    if pc.path("system-update").symlink_metadata().is_ok() {
        return true;
    }
    // the number of the file alone: btrfs names its disk differently here. A
    // chance match only means looking again later
    let held: Vec<String> = ["var/lib/dpkg/lock-frontend", "var/lib/dpkg/lock"]
        .iter()
        .filter_map(|lock| Some(format!(":{} ", fs::metadata(pc.path(lock)).ok()?.ino())))
        .collect();
    // unreadable: in doubt, somebody does
    fs::read_to_string("/proc/locks").map_or(true, |locks| {
        locks.lines().any(|line| line.contains(" WRITE ") && held.iter().any(|lock| line.contains(lock)))
    })
}
