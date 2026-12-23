// SPDX-License-Identifier: GPL-3.0-or-later
//! The PC as the checks see it: its files, its programs, its disks. In the
//! tests a folder stands for all of it.
use crate::sys;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use std::{env, fs, thread};

/// How often a unit that is still starting is looked at again.
const ON_ITS_WAY: usize = 4;

pub struct Pc {
    test: Option<PathBuf>,
    session: bool,
}

/// What systemd knows about a unit.
#[derive(Default)]
pub struct Unit {
    active: String,
    enabled: String,
}

impl Unit {
    /// It stopped by itself. One that a person stopped is "inactive".
    pub fn failed(&self) -> bool {
        self.active == "failed"
    }
    pub fn active(&self) -> bool {
        self.active == "active"
    }
    /// Off for good is a choice of the person, and so is "masked".
    pub fn wanted(&self) -> bool {
        matches!(self.enabled.as_str(), "enabled" | "enabled-runtime" | "static" | "alias" | "indirect" | "linked")
    }
}

impl Pc {
    pub fn system(test: Option<PathBuf>) -> Self {
        Pc { test, session: false }
    }

    pub fn session(test: Option<PathBuf>) -> Self {
        Pc { test, session: true }
    }

    pub fn path(&self, name: &str) -> PathBuf {
        self.test.as_deref().unwrap_or(Path::new("/")).join(name)
    }

    pub fn read(&self, name: &str) -> String {
        fs::read_to_string(self.path(name)).unwrap_or_default()
    }

    /// Of the first process: the unit of raye-care may see its own mounts.
    /// Only root may ask for that; a person sees the same as it.
    pub fn mounts(&self) -> String {
        let first = self.read("proc/1/mounts");
        if first.is_empty() { self.read("proc/self/mounts") } else { first }
    }

    /// The person's own notes: history, tries and what was said.
    pub fn person(&self) -> PathBuf {
        let folder = |name: &str| env::var_os(name).filter(|v| !v.is_empty()).map(PathBuf::from);
        let state = match &self.test {
            Some(root) => root.join("home/.local/state"),
            None => folder("XDG_STATE_HOME")
                .unwrap_or_else(|| folder("HOME").unwrap_or_default().join(".local/state")),
        };
        state.join("raye/care")
    }

    /// Gone at sign-out.
    pub fn sign_in(&self) -> PathBuf {
        match &self.test {
            Some(root) => root.join("session"),
            None => PathBuf::from(env::var_os("XDG_RUNTIME_DIR").unwrap_or_else(|| "/nonexistent".into())),
        }
        .join("raye-care")
    }

    /// Runs a program of the system, never one from the PATH, and never
    /// longer than `seconds`. What it printed when it went well.
    pub fn run(&self, name: &str, args: &[&str], seconds: u32) -> Option<String> {
        let program = match &self.test {
            Some(root) => root.join("bin").join(name),
            None if name.starts_with('/') => PathBuf::from(name),
            None => ["/usr/bin", "/usr/sbin"].iter().map(|dir| Path::new(dir).join(name)).find(|p| p.exists())?,
        };
        let done = Command::new("/usr/bin/timeout")
            .args(["--kill-after=5", &seconds.to_string()])
            .arg(program)
            .args(args)
            .env("LC_ALL", "C")
            .stdin(Stdio::null())
            .stderr(Stdio::null())
            .output()
            .ok()?;
        done.status.success().then(|| String::from_utf8_lossy(&done.stdout).into_owned())
    }

    /// A long repair in a unit of its own: ending raye-care, or a shutdown,
    /// does not cut it in the middle: it is not told to stop (SIGCONT does
    /// nothing). A shutdown waits a little over a minute: by then the watcher
    /// (stuck.rs) ended what hung, and the next start finishes the rest.
    pub fn run_apart(&self, unit: &str, command: &[&str]) {
        const NEVER: u32 = 0;
        // it may meet the same program that made the update hang
        let watch = format!("--property=Wants=raye-care-watch@{unit}.service");
        let unit = format!("--unit={unit}");
        let mut args = vec![
            "--quiet", "--wait", "--collect", &unit, &watch, "--property=KillMode=mixed", "--property=KillSignal=SIGCONT",
            "--property=TimeoutStopSec=75s", "--",
        ];
        args.extend(command);
        self.run("systemd-run", &args, NEVER);
    }

    pub fn testing(&self) -> bool {
        self.test.is_some()
    }

    /// Only before anybody signed in (start.rs).
    pub fn restart(&self) {
        self.systemctl(&["--no-block", "reboot"], 60);
    }

    fn systemctl(&self, args: &[&str], seconds: u32) -> Option<String> {
        let mut all = if self.session { vec!["--user"] } else { Vec::new() };
        all.extend(args);
        self.run("systemctl", &all, seconds)
    }

    pub fn unit(&self, name: &str) -> Unit {
        let shown = self.systemctl(&["show", "--property=LoadState,ActiveState,UnitFileState", name], 20).unwrap_or_default();
        let value = |key: &str| {
            shown.lines().find_map(|line| line.strip_prefix(key)?.strip_prefix('=')).unwrap_or_default().to_owned()
        };
        Unit { active: value("ActiveState"), enabled: value("UnitFileState") }
    }

    /// The PC is on its way down.
    pub fn stopping(&self) -> bool {
        self.show(&["--property=SystemState", "--value"]).trim() == "stopping"
    }

    /// The control group a unit runs in; None when it does not run.
    pub fn group(&self, unit: &str) -> Option<String> {
        let shown = self.systemctl(&["show", "--property=ControlGroup", "--value", unit], 20)?;
        Some(shown.trim().to_owned()).filter(|group| group.starts_with('/') && group.len() > 1 && !group.contains(".."))
    }

    /// A failed unit that is wanted. systemd starts a unit again a few times
    /// before it gives up, so a unit on its way is waited for.
    pub fn died(&self, name: &str) -> bool {
        let mut unit = self.unit(name);
        for _ in 0..ON_ITS_WAY {
            if unit.active != "activating" {
                break;
            }
            self.rest(Duration::from_secs(5));
            unit = self.unit(name);
        }
        unit.failed() && unit.wanted()
    }

    pub fn start_again(&self, name: &str) {
        // it may have failed too often in a row: systemd then refuses
        self.systemctl(&["reset-failed", name], 20);
        self.systemctl(&["restart", name], 90);
    }

    /// What systemd knows, as text.
    pub fn show(&self, what: &[&str]) -> String {
        self.systemctl(&[&["show"], what].concat(), 60).unwrap_or_default()
    }

    pub fn start_soon(&self, name: &str) {
        self.systemctl(&["start", "--no-block", name], 20);
    }

    pub fn start(&self, name: &str, seconds: u32) {
        self.systemctl(&["start", name], seconds);
    }

    /// Free bytes and size of the disk that holds `place`.
    pub fn space(&self, place: &str) -> Option<(u64, u64)> {
        let Some(root) = &self.test else { return sys::disk_space(Path::new(place)) };
        let text = fs::read_to_string(root.join("space")).ok()?;
        let mut words = text.lines().map(str::split_whitespace).find_map(|mut w| (w.next() == Some(place)).then_some(w))?;
        Some((words.next()?.parse().ok()?, words.next()?.parse().ok()?))
    }

    pub fn rest(&self, time: Duration) {
        if self.test.is_none() {
            thread::sleep(time);
        }
    }
}

/// Seconds since 1970.
pub fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs())
}
