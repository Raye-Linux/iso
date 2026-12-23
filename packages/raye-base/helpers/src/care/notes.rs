// SPDX-License-Identifier: GPL-3.0-or-later
//! What raye-care remembers, one line each, words apart by a tab:
//!   history   when, code, repaired | failed     (Settings shows it)
//!   tries     code, when
//!   open      code, failed                      (until the next start)
//! Codes and times only: nothing here says anything about the person.
use super::checks::clock::before_raye;
use super::pc::{now, Pc};
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};

const DAY: u64 = 24 * 3600;
const HISTORY_LINES: usize = 200;

pub struct Notes {
    kept: PathBuf,
    now: PathBuf,
    /// The clock is from before this Raye was made: no time means anything.
    lost: bool,
}

pub fn lines(file: &Path) -> Vec<Vec<String>> {
    let text = fs::read_to_string(file).unwrap_or_default();
    text.lines().map(|line| line.split('\t').map(str::to_owned).collect()).collect()
}

/// The whole file or the old one, never half.
pub fn write(file: &Path, lines: &[Vec<String>]) -> io::Result<()> {
    if let Some(folder) = file.parent() {
        fs::create_dir_all(folder)?;
    }
    let text: String = lines.iter().map(|line| line.join("\t") + "\n").collect();
    let new = file.with_extension("new");
    let mut out = fs::File::create(&new)?;
    out.write_all(text.as_bytes())?;
    // a repair that takes the PC down must not take its count with it
    out.sync_all()?;
    fs::rename(&new, file)?;
    file.parent().map_or(Ok(()), |folder| fs::File::open(folder)?.sync_all())
}

/// Less than `seconds` ago. A time still to come is from a clock that was
/// wrong: it does not count.
pub fn recent(when: &str, seconds: u64) -> bool {
    when.parse::<u64>().is_ok_and(|when| now().checked_sub(when).is_some_and(|age| age < seconds))
}

impl Notes {
    pub fn system(pc: &Pc) -> Self {
        Notes { kept: pc.path("var/log/raye/care"), now: pc.path("run/raye/care"), lost: before_raye(pc) }
    }

    pub fn session(pc: &Pc) -> Self {
        Notes { kept: pc.person(), now: pc.sign_in(), lost: before_raye(pc) }
    }

    pub fn open(&self) -> Vec<String> {
        lines(&self.now.join("open")).into_iter().filter_map(|line| line.into_iter().next()).collect()
    }

    /// Something Raye did at this start: (code, a time for the message).
    pub fn done(&self) -> Vec<(String, String)> {
        let all = lines(&self.now.join("started")).into_iter();
        all.filter(|line| line.len() == 3).map(|mut line| (line.remove(0), line.pop().unwrap_or_default())).collect()
    }

    pub fn say_once(&self, code: &str, when: &str) {
        complain(write(&self.now.join("started"), &[vec![code.to_owned(), "repaired".to_owned(), when.to_owned()]]));
    }

    /// Written only when it changes: a write starts the messages.
    pub fn set_open(&self, codes: &[&str]) {
        if self.open() != codes {
            let lines: Vec<_> = codes.iter().map(|code| vec![(*code).to_owned(), "failed".to_owned()]).collect();
            complain(write(&self.now.join("open"), &lines));
        }
    }

    pub fn add_open(&self, code: &str) {
        let mut open = self.open();
        if !open.iter().any(|c| c == code) {
            open.push(code.to_owned());
        }
        self.set_open(&open.iter().map(String::as_str).collect::<Vec<_>>());
    }

    /// Repaired: nothing is left to say about it.
    pub fn close(&self, code: &str) {
        let open = self.open();
        self.set_open(&open.iter().map(String::as_str).filter(|c| *c != code).collect::<Vec<_>>());
    }

    pub fn remember(&self, code: &str, end: &str) {
        let file = self.kept.join("history");
        let mut all = lines(&file);
        all.push(vec![now().to_string(), code.to_owned(), end.to_owned()]);
        let from = all.len().saturating_sub(HISTORY_LINES);
        complain(write(&file, &all[from..]));
    }

    fn tries(&self) -> Vec<Vec<String>> {
        let mut all = lines(&self.kept.join("tries"));
        // without a clock every try counts: else each start would give new ones
        all.retain(|line| line.len() == 2 && (self.lost || recent(&line[1], DAY)));
        all
    }

    pub fn tries_today(&self, code: &str) -> usize {
        self.tries().iter().filter(|line| line[0] == code).count()
    }

    /// False when it could not be written down.
    pub fn count_try(&self, code: &str) -> bool {
        let mut all = self.tries();
        all.push(vec![code.to_owned(), now().to_string()]);
        write(&self.kept.join("tries"), &all).is_ok()
    }
}

fn complain(done: io::Result<()>) {
    if let Err(error) = done {
        eprintln!("raye-care: a note could not be written: {error}");
    }
}
