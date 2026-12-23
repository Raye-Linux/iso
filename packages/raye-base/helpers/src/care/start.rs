// SPDX-License-Identifier: GPL-3.0-or-later
//! Starts that never reach the sign-in screen. Each start is written down
//! early (`count`) and crossed out when the screen is there (`good`). With
//! two failed ones behind it, a start first finishes a cut update; with
//! three, it goes back to the last state that worked, once, and restarts.
//!
//! The kernel, the boot menu and the graphics level have their own way back
//! (raye-kernel-setup, 09_raye_graphics): while one of them is trying, this
//! waits.
//!
//!   starts   good, when | begin, when, start | back, when, point's time
use super::checks::{self, clock::before_raye};
use super::notes::{lines, write, Notes};
use super::pc::{now, Pc};
use std::fs;
use std::os::unix::fs::MetadataExt;
use std::path::PathBuf;
use std::time::Duration;

const FAILED_BEFORE_REPAIR: usize = 2;
const FAILED_BEFORE_GOING_BACK: usize = 3;
/// The graphics level has its own steps: they come first.
const FAILED_ON_A_LOWER_LEVEL: usize = 6;
const GO_BACK: &str = "/usr/libexec/raye-settings/snapshot-restore";
/// Someone who sees the sign-in screen this long has a PC that starts.
const STAYS: Duration = Duration::from_secs(15);
const LOOKS: usize = 40;

struct Starts {
    file: PathBuf,
    all: Vec<Vec<String>>,
}

impl Starts {
    fn read(pc: &Pc) -> Self {
        let file = pc.path("var/log/raye/care/starts");
        let all = lines(&file);
        Starts { file, all }
    }

    fn of<'a>(&'a self, kind: &'a str) -> impl DoubleEndedIterator<Item = &'a Vec<String>> {
        self.all.iter().filter(move |line| line[0] == kind)
    }

    /// When the last good start was, 0 when there was none yet.
    fn good(&self) -> u64 {
        self.of("good").next_back().and_then(|line| line.get(1)?.parse().ok()).unwrap_or(0)
    }

    fn save(&self) -> bool {
        write(&self.file, &self.all).is_ok()
    }
}

fn this_start() -> String {
    fs::read_to_string("/proc/sys/kernel/random/boot_id").unwrap_or_default().trim().to_owned()
}

/// Installing updates, or already going back: not a start for the desktop.
/// A kernel on trial has its own way back.
fn special(pc: &Pc) -> bool {
    pc.path("system-update").symlink_metadata().is_ok()
        || pc.path("var/lib/raye-kernel/trial").exists()
        || pc.read("proc/cmdline").split_whitespace().any(|word| word.starts_with("raye.go-back="))
}

pub fn count(pc: &Pc) {
    if special(pc) {
        return;
    }
    let mut starts = Starts::read(pc);
    let this = this_start();
    // systemd may ask twice in one start
    if starts.of("begin").any(|line| line.get(2) == Some(&this)) {
        return;
    }
    starts.all.push(vec!["begin".to_owned(), now().to_string(), this]);
    starts.save();
}

pub fn repair(pc: &Pc) {
    if special(pc) {
        return;
    }
    let starts = Starts::read(pc);
    let this = this_start();
    if !starts.of("begin").any(|line| line.get(2) == Some(&this)) {
        return;
    }
    let failed = starts.of("begin").count() - 1;
    if failed < FAILED_BEFORE_REPAIR || starts.of("back").next().is_some() {
        return;
    }
    pc.run("plymouth", &["display-message", "--text=raye:repairing"], 10);
    super::run(pc, &Notes::system(pc), &[checks::PACKAGES]);
    if failed >= FAILED_BEFORE_GOING_BACK && !(on_a_lower_level(pc) && failed < FAILED_ON_A_LOWER_LEVEL) {
        if go_back(pc, starts) {
            pc.restart();
            return;
        }
    }
    pc.run("plymouth", &["display-message", "--text=raye:clear"], 10);
}

fn on_a_lower_level(pc: &Pc) -> bool {
    pc.read("proc/cmdline")
        .split_whitespace()
        .any(|word| word == "nomodeset" || word == "amdgpu.dc=0" || word.starts_with("raye.gfx_try="))
}

/// The packages changed after the last good start: only then can an earlier
/// state be better than this one.
fn changed_since(pc: &Pc, good: u64) -> bool {
    fs::metadata(pc.path("var/lib/dpkg/status")).is_ok_and(|status| u64::try_from(status.mtime()).is_ok_and(|t| t > good))
}

fn go_back(pc: &Pc, mut starts: Starts) -> bool {
    let good = starts.good();
    // without a good start or a clock there is nothing to compare with
    if good == 0 || before_raye(pc) || !changed_since(pc, good) {
        return false;
    }
    let first = starts.of("begin").find_map(|line| line.get(1)?.parse::<u64>().ok()).unwrap_or(0);
    let Some((number, when)) = last_that_worked(&points(pc), good, first) else { return false };
    // written first: whatever happens next, never a second time
    starts.all.push(vec!["back".to_owned(), now().to_string(), when.to_string()]);
    if !starts.save() {
        return false;
    }
    let tool = if pc.testing() { "snapshot-restore" } else { GO_BACK };
    let done = pc.run(tool, &["go-back", &number.to_string()], 900).is_some_and(|said| said.lines().any(|l| l == "done"));
    if !done {
        // nothing was undone: nothing to tell
        starts.all.pop();
        starts.all.push(vec!["back".to_owned(), now().to_string(), String::new()]);
        starts.save();
    }
    done
}

/// (number, when) of each restore point.
fn points(pc: &Pc) -> Vec<(u32, u64)> {
    let list = pc.run("snapper", &["--no-dbus", "-c", "root", "--csvout", "list", "--columns", "number,date"], 60);
    list.unwrap_or_default()
        .lines()
        .filter_map(|line| {
            let (number, date) = line.split_once(',')?;
            let number = number.parse().ok().filter(|n| *n > 0)?;
            Some((number, pc.run("date", &["-d", date, "+%s"], 10)?.trim().parse().ok()?))
        })
        .collect()
}

/// The first point made between the last good start and the first failed one
/// was taken before the change that broke the start. Else the newest older.
fn last_that_worked(points: &[(u32, u64)], good: u64, first_failed: u64) -> Option<(u32, u64)> {
    let before = points.iter().filter(|(_, when)| *when < first_failed);
    before
        .clone()
        .filter(|(_, when)| *when >= good)
        .min_by_key(|(_, when)| *when)
        .or_else(|| before.max_by_key(|(_, when)| *when))
        .copied()
}

/// Waits for the sign-in screen or a desktop, at most ten minutes.
pub fn good(pc: &Pc) {
    let looks = if pc.testing() { 1 } else { LOOKS };
    if !(0..looks).any(|_| {
        pc.rest(STAYS);
        screen_is_up(pc)
    }) {
        return;
    }
    let mut starts = Starts::read(pc);
    let failed = starts.of("begin").count().saturating_sub(1);
    let back = starts.of("back").next_back().and_then(|line| line.get(2).cloned()).filter(|when| !when.is_empty());
    let notes = Notes::system(pc);
    if let Some(when) = back {
        notes.remember("RAYE-START-02", "repaired");
        notes.say_once("RAYE-START-02", &when);
    } else if failed >= FAILED_BEFORE_REPAIR {
        notes.remember("RAYE-START-01", "repaired");
        notes.say_once("RAYE-START-01", "");
    }
    // of a start after failed ones or after new packages, the time says nothing
    let usual = failed == 0 && starts.good() > 0 && !changed_since(pc, starts.good());
    starts.all = vec![vec!["good".to_owned(), now().to_string()]];
    starts.save();
    super::slow::look(pc, usual);
}

fn screen_is_up(pc: &Pc) -> bool {
    pc.run("loginctl", &["list-sessions", "--no-legend"], 20).is_some_and(|list| {
        list.lines().any(|line| {
            let words: Vec<_> = line.split_whitespace().collect();
            words.contains(&"seat0") && (words.contains(&"greeter") || words.contains(&"user"))
        })
    })
}
