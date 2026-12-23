// SPDX-License-Identifier: GPL-3.0-or-later
//! An update that hangs: a program that dpkg started waits for something
//! that never comes, and the update with it. This looks once a minute, as
//! long as the update runs (release/care, raye-care-watch@.service), and
//! ends that one program. dpkg notes that it failed, goes on with the rest
//! and leaves nothing half written; dpkg and apt themselves are never ended.
use super::notes::Notes;
use super::pc::Pc;
use std::collections::HashMap;
use std::fs;
use std::time::Duration;

const AT_START: &str = "raye-update-install.service";
const CODE: &str = "RAYE-UPD-04";
/// Between two looks at the update, and at whether the PC shuts down.
const LOOK: u32 = 60;
const STEP: u32 = 10;
/// Without any work done: no processor time, nothing read, nothing written.
const STUCK: u32 = 15 * 60;
/// Somebody waits for the PC to go off: raye-care's own repairs get 75
/// seconds there in all.
const STUCK_AT_SHUTDOWN: u32 = 20;
/// Looks, five seconds apart, until the update shows.
const BEGINS: usize = 12;
/// More than this and freeing it does not help.
const MOST: usize = 4;

#[derive(Clone, Debug, PartialEq)]
struct Program {
    pid: u32,
    parent: u32,
    name: String,
    /// Start time, processor time, bytes read and written: all of them only
    /// grow, and another program with this number starts at another time.
    work: [u64; 4],
}

#[derive(Default)]
struct Watch {
    seen: HashMap<u32, ([u64; 4], u32)>,
}

impl Watch {
    /// `passed` seconds after the last look; the program to end, when one did
    /// nothing for `limit` seconds.
    fn look(&mut self, now: &[Program], passed: u32, limit: u32) -> Option<Program> {
        let waited = |p: &Program| match self.seen.get(&p.pid) {
            Some((work, waited)) if *work == p.work => waited + passed,
            _ => 0,
        };
        self.seen = now.iter().map(|p| (p.pid, (p.work, waited(p)))).collect();
        // the last one of each chain is what the others wait for
        let last = now.iter().filter(|p| started_by_dpkg(p, now) && !now.iter().any(|child| child.parent == p.pid));
        // one that still works is a sign that the update does
        let waits: Vec<_> = last.map(|p| (p, self.seen[&p.pid].1)).collect();
        if waits.iter().any(|(_, waited)| *waited < limit) {
            return None;
        }
        waits.into_iter().map(|(p, _)| p.clone()).next()
    }
}

fn of_dpkg(name: &str) -> bool {
    name.starts_with("dpkg")
}

/// Below dpkg, and not a part of dpkg itself.
fn started_by_dpkg(program: &Program, all: &[Program]) -> bool {
    let above = |p: &Program| all.iter().find(|other| other.pid == p.parent);
    let mut at = Some(program);
    // a chain is never that long: no endless walk over odd numbers
    for _ in 0..64 {
        at = at.and_then(above);
        match at {
            Some(p) if p.name == "dpkg" => return !of_dpkg(&program.name),
            Some(_) => {}
            None => return false,
        }
    }
    false
}

/// "12 (name) S 1 ...": the name may hold spaces and brackets.
fn program(pc: &Pc, pid: u32) -> Option<Program> {
    let stat = pc.read(&format!("proc/{pid}/stat"));
    let (front, rest) = stat.rsplit_once(')')?;
    let name = front.split_once('(')?.1.to_owned();
    let words: Vec<&str> = rest.split_whitespace().collect();
    let number = |n: usize| words.get(n).and_then(|w| w.parse::<u64>().ok());
    let io = pc.read(&format!("proc/{pid}/io"));
    let bytes = |key: &str| io.lines().find_map(|l| l.strip_prefix(key)?.trim().parse::<u64>().ok()).unwrap_or(0);
    Some(Program {
        pid,
        parent: u32::try_from(number(1)?).ok()?,
        name,
        work: [number(19)?, number(11)? + number(12)?, bytes("rchar:"), bytes("wchar:")],
    })
}

/// Everything the update runs; None when it ended.
fn running(pc: &Pc, unit: &str) -> Option<Vec<Program>> {
    let group = pc.group(unit)?;
    let list = fs::read_to_string(pc.path(&format!("sys/fs/cgroup{group}/cgroup.procs"))).ok()?;
    let all: Vec<_> = list.lines().filter_map(|pid| program(pc, pid.parse().ok()?)).collect();
    (!all.is_empty()).then_some(all)
}

pub fn watch(pc: &Pc, unit: &str) {
    let mut watch = Watch::default();
    let mut ended = 0;
    // it begins together with the update
    for _ in 0..BEGINS {
        if running(pc, unit).is_some() {
            break;
        }
        pc.rest(Duration::from_secs(5));
    }
    let mut passed = 0;
    let mut down = pc.stopping();
    while let Some(now) = running(pc, unit) {
        if down {
            pc.run("plymouth", &["display-message", "--text=raye:finishing-updates"], 5);
        }
        if let Some(stuck) = watch.look(&now, passed, if down { STUCK_AT_SHUTDOWN } else { STUCK }) {
            if ended == MOST && !down {
                Notes::system(pc).remember(CODE, "failed");
                Notes::system(pc).add_open(CODE);
                return;
            }
            ended += 1;
            eprintln!("raye-care: {unit}: {} hangs, ending it", stuck.name);
            end(pc, &stuck, if down { STEP / 2 } else { STEP * 2 });
        }
        passed = 0;
        // a shutdown is noticed within one step
        while passed < if down { STEP } else { LOOK } {
            pc.rest(Duration::from_secs(STEP.into()));
            passed += STEP;
            down = down || pc.stopping();
        }
    }
    if ended > 0 {
        Notes::system(pc).remember(CODE, "repaired");
        // whether the update is whole now is for the check of the packages;
        // an install at start is followed by a start, which looks too
        if unit != AT_START && !down {
            pc.start_soon("raye-care.service");
        }
    }
}

/// Asked first, then made to. Only when it is still the same program.
fn end(pc: &Pc, stuck: &Program, patience: u32) {
    for signal in ["-TERM", "-KILL"] {
        if program(pc, stuck.pid).is_none_or(|p| p.work[0] != stuck.work[0]) {
            return;
        }
        pc.run("kill", &[signal, &stuck.pid.to_string()], 10);
        pc.rest(Duration::from_secs(patience.into()));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn p(pid: u32, parent: u32, name: &str, used: u64) -> Program {
        Program { pid, parent, name: name.to_owned(), work: [pid.into(), used, 0, 0] }
    }

    fn update(script: u64) -> Vec<Program> {
        vec![p(1, 0, "raye-update", 5), p(2, 1, "apt-get", 9), p(3, 2, "dpkg", 7), p(4, 3, "foo.postinst", 1), p(5, 4, "systemctl", script)]
    }

    fn minutes(watch: &mut Watch, all: &[Program], n: u32) -> Option<u32> {
        (0..n).find_map(|_| watch.look(all, 60, STUCK)).map(|p| p.pid)
    }

    #[test]
    fn ends_the_last_program_after_the_limit_and_not_before() {
        let mut watch = Watch::default();
        assert_eq!(minutes(&mut watch, &update(3), STUCK / 60), None);
        assert_eq!(minutes(&mut watch, &update(3), 1), Some(5));
    }

    #[test]
    fn a_little_work_starts_the_count_again() {
        let mut watch = Watch::default();
        assert_eq!(minutes(&mut watch, &update(3), STUCK / 60), None);
        assert_eq!(minutes(&mut watch, &update(4), STUCK / 60), None);
    }

    #[test]
    fn another_program_with_the_same_number_is_another_program() {
        let mut watch = Watch::default();
        minutes(&mut watch, &update(3), STUCK / 60);
        let mut next = update(3);
        next[4].work[0] += 1;
        assert_eq!(watch.look(&next, 60, STUCK), None);
    }

    #[test]
    fn dpkg_apt_and_what_is_not_below_dpkg_are_never_ended() {
        let quiet = vec![p(1, 0, "raye-update", 5), p(2, 1, "apt-get", 9), p(3, 2, "dpkg", 7), p(4, 3, "dpkg-deb", 1), p(6, 2, "http", 1)];
        assert_eq!(minutes(&mut Watch::default(), &quiet, 99), None);
        assert_eq!(minutes(&mut Watch::default(), &quiet[..3], 99), None);
    }

    #[test]
    fn nothing_is_ended_while_a_program_beside_it_works() {
        let mut watch = Watch::default();
        for used in 0..99 {
            let mut all = update(3);
            all.push(p(7, 4, "zstd", used));
            assert_eq!(watch.look(&all, 60, STUCK), None);
        }
    }
    #[test]
    fn at_a_shutdown_the_time_it_hung_before_counts() {
        let mut watch = Watch::default();
        assert_eq!(minutes(&mut watch, &update(3), 3), None);
        assert_eq!(watch.look(&update(3), 10, STUCK_AT_SHUTDOWN).map(|p| p.pid), Some(5));
        assert_eq!(watch.look(&update(4), 10, STUCK_AT_SHUTDOWN), None);
    }
}
