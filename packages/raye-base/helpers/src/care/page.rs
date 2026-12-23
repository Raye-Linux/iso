// SPDX-License-Identifier: GPL-3.0-or-later
//! "Check my PC" in Settings: the same checks and repairs as the ones that
//! run by themselves, on a click. Settings reads one line each, as from its
//! own troubleshooter:
//!   begin NAME
//!   check NAME ok | check NAME problem REPAIR user|admin|none
//!   fixed REPAIR | failed REPAIR
use super::checks::{self, Check};
use super::notes::Notes;
use super::pc::Pc;
use super::{restore_point, SETTLE};
use std::fs;
use std::os::unix::fs::MetadataExt;

struct Line {
    name: &'static str,
    check: Check,
    repair: &'static str,
}

const fn line(name: &'static str, check: Check, repair: &'static str) -> Line {
    Line { name, check, repair }
}

const SYSTEM: [Line; 8] = [
    line("disk-health", checks::READ_ONLY, "copy-files"),
    line("disk-space", checks::NEARLY_FULL, "care-space"),
    line("network-service", checks::NETWORK, "care-network"),
    line("network-names", checks::NAMES, "care-names"),
    line("clock", checks::CLOCK, "care-clock"),
    line("update-packages", checks::PACKAGES, "care-updates"),
    line("boot-space", checks::BOOT, "care-boot"),
    line("printer-stopped", checks::PRINTER, "care-printer"),
];
const SESSION: [Line; 2] =
    [line("audio-service", checks::SOUND, "care-sound"), line("taskbar", checks::TASKBAR, "care-taskbar")];

pub fn check(system: &Pc, session: &Pc) {
    let all = SYSTEM.iter().map(|line| (system, line, "admin")).chain(SESSION.iter().map(|line| (session, line, "user")));
    for (pc, line, who) in all {
        println!("begin {}", line.name);
        if !(line.check.see)(pc) {
            println!("check {} ok", line.name);
            continue;
        }
        let who = if line.check.repair.is_some() { who } else { "none" };
        println!("check {} problem {} {who}", line.name, line.repair);
    }
}

/// The system's repairs only as root, those of the session only as the person.
pub fn fix(system: &Pc, session: &Pc, names: &[&str]) {
    let root = fs::metadata("/proc/self").is_ok_and(|me| me.uid() == 0);
    for name in names {
        let named = |line: &&Line| line.repair == *name;
        let found = SYSTEM.iter().find(named).filter(|_| root || system.testing()).map(|line| (system, Notes::system(system), line));
        let found = found.or_else(|| {
            SESSION.iter().find(named).filter(|_| !root || session.testing()).map(|line| (session, Notes::session(session), line))
        });
        let done = found.is_some_and(|(pc, notes, line)| repaired(pc, &notes, &line.check));
        println!("{} {name}", if done { "fixed" } else { "failed" });
    }
}

/// One try. A click is not counted: the person decides how often.
fn repaired(pc: &Pc, notes: &Notes, check: &Check) -> bool {
    if !(check.see)(pc) {
        return true;
    }
    let Some(repair) = check.repair else { return false };
    if (check.restore_point)(pc) && !restore_point(pc) {
        return false;
    }
    repair(pc, 0);
    pc.rest(SETTLE);
    let done = !(check.see)(pc);
    notes.remember(check.code, if done { "repaired" } else { "failed" });
    if done {
        notes.close(check.code);
    }
    done
}
