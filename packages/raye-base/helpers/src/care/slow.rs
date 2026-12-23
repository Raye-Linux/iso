// SPDX-License-Identifier: GPL-3.0-or-later
//! A start much slower than this PC's own usual. Each good start leaves its
//! time (`speed`, milliseconds); two slow ones in a row are looked into.
use super::notes::{lines, write, Notes};
use super::pc::Pc;
use super::restore_point;
use std::fs;

const CODE: &str = "RAYE-START-03";
const KEPT: usize = 10;
/// Fewer starts say nothing about what is usual.
const ENOUGH: usize = 5;
const MUCH_MS: u64 = 15_000;
/// Another name for the one this PC has (sddm).
const SCREEN: &str = "display-manager.service";

/// Much slower than the middle one of the starts before.
fn slow(before: &[u64], now: u64) -> bool {
    let mut sorted = before.to_vec();
    sorted.sort_unstable();
    before.len() >= ENOUGH && {
        let usual = sorted[sorted.len() / 2];
        now > usual + MUCH_MS && now > usual / 2 * 3
    }
}

#[derive(Debug, PartialEq)]
struct Unit {
    name: String,
    /// Milliseconds since the kernel started.
    began: u64,
    ready: u64,
}

/// "Id=.. InactiveExitTimestampMonotonic=.. ActiveEnterTimestampMonotonic=..",
/// one group of lines for each unit, in microseconds.
fn units(said: &str) -> Vec<Unit> {
    let read = |group: &str| {
        let value = |key: &str| group.lines().find_map(|line| line.strip_prefix(key)?.strip_prefix('='));
        let time = |key: &str| value(key)?.parse::<u64>().ok().filter(|t| *t > 0).map(|t| t / 1000);
        Some(Unit {
            name: value("Id")?.to_owned(),
            began: time("InactiveExitTimestampMonotonic")?,
            ready: time("ActiveEnterTimestampMonotonic")?,
        })
    };
    said.split("\n\n").filter_map(read).filter(|unit| unit.ready >= unit.began).collect()
}

/// From the first program to the sign-in screen, without the time a person
/// took to type the password of the disk.
fn took(units: &[Unit], screen: &str, first: u64) -> Option<u64> {
    let screen = units.iter().find(|unit| unit.name == screen)?.ready;
    let typing: u64 = units.iter().filter(|u| u.name.starts_with("systemd-cryptsetup@")).map(|u| u.ready - u.began).sum();
    screen.checked_sub(first)?.checked_sub(typing)
}

const TIMEOUT: &str = "x-systemd.device-timeout";

/// Swap that is in the list but no longer on this PC: every start waits a
/// minute and a half for it. The line stays, with a short
/// wait: "nofail" alone only makes the loss no fault, systemd waits as long.
fn no_wait_for_lost_swap(pc: &Pc) -> bool {
    let table = pc.read("etc/fstab");
    let new: Vec<String> = table.lines().map(|line| without_wait(pc, line).unwrap_or_else(|| line.to_owned())).collect();
    let new = new.join("\n") + "\n";
    if new == table || !restore_point(pc) {
        return false;
    }
    let file = pc.path("etc/fstab");
    let beside = pc.path("etc/fstab.raye-care");
    // the same rights as before: a new file takes those of the copy
    fs::copy(&file, &beside).is_ok() && fs::write(&beside, new).is_ok() && fs::rename(&beside, &file).is_ok()
}

fn without_wait(pc: &Pc, line: &str) -> Option<String> {
    let words: Vec<&str> = line.split_whitespace().collect();
    let [drive, _, "swap", options, ..] = words.as_slice() else { return None };
    let has = |start: &str| options.split(',').any(|o| o.starts_with(start));
    if drive.starts_with('#') || has("noauto") || has(TIMEOUT) {
        return None;
    }
    let place = match drive.split_once('=') {
        Some(("UUID", id)) => format!("dev/disk/by-uuid/{}", id.trim_matches('"')),
        Some(("PARTUUID", id)) => format!("dev/disk/by-partuuid/{}", id.trim_matches('"')),
        Some(("LABEL", id)) => format!("dev/disk/by-label/{}", id.trim_matches('"')),
        Some(_) => return None,
        None => drive.strip_prefix("/dev/").map(|name| format!("dev/{name}"))?,
    };
    (!pc.path(&place).exists()).then(|| {
        let mut words = words.clone();
        let nofail = if has("nofail") { "" } else { ",nofail" };
        let options = format!("{options}{nofail},{TIMEOUT}=10s");
        words[3] = &options;
        words.join(" ")
    })
}

/// After a good start. `usual` is false for the first start after a change
/// of the packages: that one is always slower.
pub fn look(pc: &Pc, usual: bool) {
    if !usual {
        return;
    }
    let properties = "--property=Id,InactiveExitTimestampMonotonic,ActiveEnterTimestampMonotonic";
    let units = units(&pc.show(&[properties, "*"]));
    let first = pc.show(&["--property=UserspaceTimestampMonotonic", "--value"]).trim().parse::<u64>().unwrap_or(0) / 1000;
    let screen = pc.show(&["--property=Id", "--value", SCREEN]);
    let screen = screen.trim();
    let Some(now) = took(&units, screen, first) else { return };
    let file = pc.path("var/log/raye/care/speed");
    let mut all: Vec<u64> = lines(&file).iter().filter_map(|line| line.first()?.parse().ok()).collect();
    let twice = slow(&all, now) && all.split_last().is_some_and(|(last, before)| slow(before, *last));
    all.push(now);
    let from = all.len().saturating_sub(KEPT + 1);
    let rows: Vec<_> = all[from..].iter().map(|ms| vec![ms.to_string()]).collect();
    if write(&file, &rows).is_err() || !twice {
        return;
    }
    let mut longest: Vec<&Unit> = units.iter().filter(|u| u.name.ends_with(".service") && u.name != screen).collect();
    longest.sort_by_key(|u| std::cmp::Reverse(u.ready - u.began));
    for unit in longest.iter().take(3) {
        eprintln!("raye-care: slow start of {now} ms: {} took {} ms", unit.name, unit.ready - unit.began);
    }
    let notes = Notes::system(pc);
    let repaired = no_wait_for_lost_swap(pc);
    notes.remember(CODE, if repaired { "repaired" } else { "failed" });
    if !repaired {
        notes.say_once(CODE, "");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_start_far_from_the_usual_is_slow() {
        let usual = [9000, 11_000, 10_000, 9500, 60_000];
        assert!(slow(&usual, 30_000));
        assert!(!slow(&usual, 24_000));
        assert!(!slow(&usual[..4], 90_000));
        // an old PC that always needs a minute
        assert!(!slow(&[60_000; 6], 80_000));
        assert!(slow(&[60_000; 6], 100_000));
        // the new usual, after a while
        assert!(!slow(&[10_000, 10_000, 40_000, 40_000, 40_000], 41_000));
    }

    #[test]
    fn the_password_of_the_disk_is_not_the_start() {
        let said = "Id=sddm.service\nInactiveExitTimestampMonotonic=30000000\nActiveEnterTimestampMonotonic=31000000\n\n\
                    Id=systemd-cryptsetup@luks.service\nInactiveExitTimestampMonotonic=5000000\nActiveEnterTimestampMonotonic=25000000\n\n\
                    Id=never.service\nInactiveExitTimestampMonotonic=0\nActiveEnterTimestampMonotonic=0\n";
        let units = units(said);
        assert_eq!(units.len(), 2);
        assert_eq!(took(&units, "sddm.service", 2000), Some(9000));
    }
}
