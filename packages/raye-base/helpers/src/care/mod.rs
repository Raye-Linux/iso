// SPDX-License-Identifier: GPL-3.0-or-later
//! raye-care: sees the problems a person would otherwise have to look up,
//! repairs what is safe to repair and says the rest in plain words. It looks
//! and exits; systemd starts it (release/care).
//!
//!   raye-care look           the system's checks, as root
//!   raye-care start-count | start-repair | started   starts that fail (start.rs)
//!   raye-care watch-update UNIT   frees an update that hangs (stuck.rs)
//!   raye-care look-session   the checks of the person's session
//!   raye-care check          one line for each check, for "Check my PC" in Settings
//!   raye-care fix NAME...    the repairs a person asked for there
//!   raye-care tell           shows what is not repaired, once a day each
//!   raye-care show CODE      one message, and what its button does
//!   raye-care words          every message, for the translators and the tests
//!
//! Every check goes the same way (`run`): seen twice, at most two tries a
//! day, a restore point first when files of the system change, and a second
//! look that says whether the repair worked.
mod checks;
mod notes;
mod page;
mod pc;
mod slow;
mod start;
mod stuck;
mod tell;
mod words;

use notes::Notes;
use pc::Pc;
use std::ffi::OsString;
use std::path::PathBuf;
use std::process::ExitCode;
use std::time::Duration;

/// Between the two looks of one check, and between a repair and its proof.
const SETTLE: Duration = Duration::from_secs(5);
const TRIES_A_DAY: usize = 2;

pub struct Check {
    /// What a person can read out to support.
    pub code: &'static str,
    /// True only for a real problem: something turned off on purpose is none.
    pub see: fn(&Pc) -> bool,
    /// None: nothing here is safe to do without the person. The number is the
    /// try, 0 first. What it returns is not trusted: `see` has the last word.
    pub repair: Option<fn(&Pc, usize)>,
    /// The repair will change files of the system: a restore point first.
    pub restore_point: fn(&Pc) -> bool,
    /// Nothing to say when it stays: another notice does.
    pub quiet: bool,
}

/// True when a restore point was made, or this PC does not make any.
fn restore_point(pc: &Pc) -> bool {
    !pc.path("etc/snapper/configs/root").exists()
        || pc.run("snapper", &["--no-dbus", "-c", "root", "create", "-c", "number", "-d", "Before Raye repaired a problem"], 120).is_some()
}

fn repaired(pc: &Pc, notes: &Notes, check: &Check, repair: fn(&Pc, usize)) -> bool {
    let most = if check.quiet { 1 } else { TRIES_A_DAY };
    let mut done = notes.tries_today(check.code);
    let mut saved = !(check.restore_point)(pc);
    while done < most {
        // a try that cannot be counted could be repeated for ever
        if !notes.count_try(check.code) {
            return false;
        }
        saved = saved || restore_point(pc);
        if !saved {
            return false;
        }
        repair(pc, done);
        pc.rest(SETTLE);
        if !(check.see)(pc) {
            return true;
        }
        done += 1;
    }
    false
}

/// Looks at every check; returns the codes of the problems that stay.
fn run(pc: &Pc, notes: &Notes, checks: &[Check]) -> Vec<&'static str> {
    let before = notes.open();
    let mut open = Vec::new();
    for check in checks {
        if !(check.see)(pc) {
            continue;
        }
        pc.rest(SETTLE);
        if !(check.see)(pc) {
            continue;
        }
        if check.repair.is_some_and(|repair| repaired(pc, notes, check, repair)) {
            notes.remember(check.code, "repaired");
        } else if !check.quiet {
            if !before.iter().any(|code| code == check.code) {
                notes.remember(check.code, "failed");
            }
            open.push(check.code);
        }
    }
    notes.set_open(&open);
    open
}

/// The image on a USB stick is not a PC to repair.
fn live(pc: &Pc) -> bool {
    pc.read("proc/cmdline").split_whitespace().any(|word| word == "boot=casper")
}

pub fn main(args: &[OsString]) -> ExitCode {
    let args: Vec<&str> = args.iter().filter_map(|a| a.to_str()).collect();
    // only the tests name a folder; no unit does
    let (root, words) = match args.as_slice() {
        ["--test-root", root, rest @ ..] => (Some(PathBuf::from(root)), rest),
        rest => (None, rest),
    };
    match words {
        ["look"] => {
            let pc = Pc::system(root);
            if !live(&pc) {
                run(&pc, &Notes::system(&pc), &checks::SYSTEM);
            }
        }
        [word @ ("start-count" | "start-repair" | "started")] => {
            let pc = Pc::system(root);
            if !live(&pc) {
                match *word {
                    "start-count" => start::count(&pc),
                    "start-repair" => start::repair(&pc),
                    _ => start::good(&pc),
                }
            }
        }
        ["watch-update", unit] => stuck::watch(&Pc::system(root), unit),
        ["look-session"] => {
            let pc = Pc::session(root);
            if !live(&pc) {
                run(&pc, &Notes::session(&pc), &checks::SESSION);
                tell::tell(&pc);
            }
        }
        ["check"] => page::check(&Pc::system(root.clone()), &Pc::session(root)),
        ["fix", names @ ..] if !names.is_empty() => page::fix(&Pc::system(root.clone()), &Pc::session(root), names),
        ["tell"] => tell::tell(&Pc::session(root)),
        ["show", code] => return tell::show(code, ""),
        ["show", code, when] => return tell::show(code, when),
        ["words"] => words::print(),
        _ => {
            eprintln!("usage: raye-care look | start-count | start-repair | started | watch-update UNIT | look-session | check | fix NAME... | tell | show CODE | words");
            return ExitCode::from(2);
        }
    }
    ExitCode::SUCCESS
}
