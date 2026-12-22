// SPDX-License-Identifier: GPL-3.0-or-later
//! Energy saver, by itself: on when the charger comes out, off when it goes
//! in. A session service (raye-energy-saver.service). It follows the battery
//! and the setting of Settings > System > Power & battery,
//! ~/.config/raye-settingsrc [EnergySaver]:
//!
//!   TurnOnAt=100           percent; 0 never, 100 whenever on battery (the
//!                          default), 10..50 only once the battery is down
//!                          to that level
//!   LowerBrightness=false  true: a little dimmer while it is on (off by
//!                          default: unplugging must not change the screen
//!                          by itself)
//!
//! Energy saver is the power-saver profile of the power daemon. The service
//! puts it on once for each time on battery, and puts back the mode the
//! person had when the charger goes in. It never fights the person: when
//! they turn it off, or pick another mode, while on battery, it says nothing
//! more until the charger has been plugged in again. A person who chose Best
//! performance is not moved to Energy saver by the plain "on battery" rule,
//! only by a low battery.
//!
//!   raye-energy-saver            run until the session ends
//!   raye-energy-saver --once     decide once and exit
//!   raye-energy-saver --steps    decide at each line of stdin (tests)
use crate::sys::{Target, Waiter};
use std::ffi::OsString;
use std::io::BufRead;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};
use std::time::Duration;
use std::{env, fs};

const SAVER: &str = "power-saver";
/// While waiting for a battery level, which changes without an event on some
/// PCs, or for an answer of the power daemon.
const POLL: Duration = Duration::from_secs(60);
/// While only the charger or the settings can change something: both wake
/// the service, this is for a PC that says nothing.
const REST: Duration = Duration::from_secs(600);
/// Events come in bursts.
const SETTLE: Duration = Duration::from_secs(1);
const ALWAYS: u32 = 100;
/// Of the maximum, never raised.
const DIM_PERCENT: u64 = 70;
/// name, path and interface of the power daemon
const POWER_DAEMON: [&str; 3] = [
    "org.freedesktop.UPower.PowerProfiles",
    "/org/freedesktop/UPower/PowerProfiles",
    "org.freedesktop.UPower.PowerProfiles",
];

fn read(path: &Path) -> Option<String> {
    fs::read_to_string(path).ok().map(|t| t.trim().to_owned())
}

fn number<T: std::str::FromStr>(path: &Path) -> Option<T> {
    read(path)?.parse().ok()
}

/// The folders in `base`, by name.
fn devices(base: &Path) -> Vec<PathBuf> {
    let mut found: Vec<PathBuf> = fs::read_dir(base).into_iter().flatten().flatten().map(|e| e.path()).collect();
    found.sort();
    found
}

/// The level when the PC runs on its battery.
#[derive(Debug, PartialEq)]
enum Power {
    Charger,
    Battery(u32),
}

fn power(root: &Path) -> Power {
    let (mut level, mut mains, mut plugged, mut discharging) = (None::<u32>, false, false, false);
    for device in devices(&root.join("sys/class/power_supply")) {
        match read(&device.join("type")).as_deref() {
            Some("Battery") => {
                if let Some(capacity) = number(&device.join("capacity")) {
                    level = Some(level.map_or(capacity, |l| l.min(capacity)));
                }
                discharging |= read(&device.join("status")).as_deref() == Some("Discharging");
            }
            Some("Mains") => {
                mains = true;
                plugged |= read(&device.join("online")).as_deref() == Some("1");
            }
            _ => {}
        }
    }
    match level {
        Some(level) if (mains && !plugged) || (!mains && discharging) => Power::Battery(level),
        _ => Power::Charger,
    }
}

#[derive(Debug, PartialEq)]
struct Settings {
    turn_on_at: u32,
    dims: bool,
}

impl Settings {
    fn parse(content: &str) -> Self {
        let mut settings = Settings { turn_on_at: ALWAYS, dims: false };
        let mut inside = false;
        for line in content.lines().map(str::trim) {
            if line.starts_with('[') {
                inside = line == "[EnergySaver]";
            }
            let Some((key, value)) = line.split_once('=').filter(|_| inside) else { continue };
            match (key.trim(), value.trim()) {
                ("TurnOnAt", v) => {
                    settings.turn_on_at = v.parse::<i64>().map_or(ALWAYS, |n| n.clamp(0, 100) as u32);
                }
                ("LowerBrightness", v) => {
                    settings.dims = matches!(v.to_ascii_lowercase().as_str(), "true" | "1" | "yes" | "on");
                }
                _ => {}
            }
        }
        settings
    }

    /// Energy saver belongs on, at this level of the battery.
    fn wants_saver(&self, level: u32) -> bool {
        self.turn_on_at >= ALWAYS || (self.turn_on_at > 0 && level <= self.turn_on_at)
    }
}

struct Dimmed {
    screen: String,
    before: u64,
    target: u64,
}

struct Saver {
    root: PathBuf,
    /// raye-settingsrc
    file: PathBuf,
    busctl: OsString,
    /// the mode to go back to, while Energy saver is on because of us
    prior: Option<String>,
    /// already decided for this stay on battery
    engaged: bool,
    dimmed: Option<Dimmed>,
}

impl Saver {
    fn from_env() -> Self {
        let var = |name: &str| env::var_os(name).filter(|v| !v.is_empty());
        let config = var("XDG_CONFIG_HOME")
            .map_or_else(|| PathBuf::from(var("HOME").unwrap_or_default()).join(".config"), PathBuf::from);
        Saver {
            root: var("RAYE_POWER_ROOT").unwrap_or_else(|| "/".into()).into(),
            file: config.join("raye-settingsrc"),
            busctl: var("RAYE_POWER_BUSCTL").unwrap_or_else(|| "busctl".into()),
            prior: None,
            engaged: false,
            dimmed: None,
        }
    }

    fn settings(&self) -> Settings {
        Settings::parse(&read(&self.file).unwrap_or_default())
    }

    fn busctl(&self, args: &[&str]) -> Option<String> {
        let done = Command::new(&self.busctl)
            .arg("--system")
            .args(args)
            .stdin(Stdio::null())
            .stderr(Stdio::null())
            .output()
            .ok()?;
        done.status.success().then(|| String::from_utf8_lossy(&done.stdout).trim().to_owned())
    }

    fn profile(&self) -> Option<String> {
        let [name, path, interface] = POWER_DAEMON;
        // s "balanced"
        let answer = self.busctl(&["get-property", name, path, interface, "ActiveProfile"])?;
        Some(answer.strip_prefix("s \"")?.strip_suffix('"')?.to_owned())
    }

    fn set_profile(&self, profile: &str) -> bool {
        let [name, path, interface] = POWER_DAEMON;
        self.busctl(&["set-property", name, path, interface, "ActiveProfile", "s", profile]).is_some()
    }

    /// The first screen's name, brightness and maximum.
    fn backlight(&self) -> Option<(String, u64, u64)> {
        devices(&self.root.join("sys/class/backlight")).into_iter().find_map(|screen| {
            let maximum = number(&screen.join("max_brightness")).filter(|m| *m > 0)?;
            let name = screen.file_name()?.to_str()?.to_owned();
            Some((name, number(&screen.join("brightness"))?, maximum))
        })
    }

    /// Through the session: no root needed.
    fn set_brightness(&self, screen: &str, value: u64) -> bool {
        self.busctl(&[
            "call",
            "org.freedesktop.login1",
            "/org/freedesktop/login1/session/auto",
            "org.freedesktop.login1.Session",
            "SetBrightness",
            "ssu",
            "backlight",
            screen,
            &value.to_string(),
        ])
        .is_some()
    }

    fn dim(&mut self) {
        let Some((screen, before, maximum)) = self.backlight().filter(|_| self.dimmed.is_none()) else { return };
        let target = maximum * DIM_PERCENT / 100;
        if before > target && self.set_brightness(&screen, target) {
            self.dimmed = Some(Dimmed { screen, before, target });
        }
    }

    fn undim(&mut self) {
        let Some(dimmed) = self.dimmed.take() else { return };
        // the person changed it meanwhile: not ours to put back
        if let Some((screen, now, _)) = self.backlight() {
            if screen == dimmed.screen && now.abs_diff(dimmed.target) <= 1 {
                self.set_brightness(&screen, dimmed.before);
            }
        }
    }

    /// Gives the mode back, unless the person picked another one meanwhile.
    fn release(&mut self, current: &str) {
        if let Some(prior) = self.prior.take() {
            if current == SAVER {
                self.set_profile(&prior);
            }
        }
        self.undim();
    }

    fn step(&mut self) -> &'static str {
        let power = power(&self.root);
        let Some(current) = self.profile() else { return "no power daemon" };
        let Power::Battery(level) = power else {
            // the charger is in: take back what we did, and start over
            self.release(&current);
            self.engaged = false;
            return "charger";
        };
        let settings = self.settings();

        // the person moved away from Energy saver while on battery: theirs now
        if self.prior.is_some() && current != SAVER {
            self.prior = None;
            self.undim();
        }

        if !settings.wants_saver(level) {
            // the person switched the automatic rule off: give the mode back
            if self.prior.is_some() {
                self.release(&current);
            }
            return "battery";
        }
        if self.prior.is_some() {
            if !settings.dims {
                self.undim();
            }
            return "battery";
        }
        if current == SAVER {
            self.engaged = true;
        } else if !self.engaged {
            // Best performance is a choice: the plain rule respects it, a flat battery does not
            let respected = settings.turn_on_at >= ALWAYS && current == "performance";
            if !respected && self.set_profile(SAVER) {
                self.prior = Some(current);
                self.engaged = true;
                if settings.dims {
                    self.dim();
                }
                return "saver on";
            }
            self.engaged = true;
        }
        "battery"
    }

    /// Decides, then says how long nothing but an event can change it.
    fn decide(&mut self) -> Duration {
        let given_back = self.prior.is_none() && !self.engaged && self.dimmed.is_none();
        if given_back {
            let Power::Battery(level) = power(&self.root) else { return REST };
            let settings = self.settings();
            if !settings.wants_saver(level) {
                return if settings.turn_on_at == 0 { REST } else { POLL };
            }
        }
        let said = self.step();
        let settled = said == "charger" || (self.engaged && self.dimmed.is_none());
        if said != "no power daemon" && settled { REST } else { POLL }
    }
}

pub fn main(args: &[OsString]) -> ExitCode {
    let mut saver = Saver::from_env();
    match args.first().and_then(|a| a.to_str()) {
        Some("--once") => println!("{}", saver.step()),
        Some("--steps") => {
            for _ in std::io::stdin().lock().lines() {
                println!("{}", saver.step());
            }
        }
        _ => {
            let mut waiter = Waiter::new(vec![Target::File(saver.file.clone())]).with_power();
            loop {
                let watched = waiter.watch();
                let rest = saver.decide();
                if waiter.wait(if watched { rest } else { POLL }) {
                    std::thread::sleep(SETTLE);
                }
            }
        }
    }
    ExitCode::SUCCESS
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_damaged_settings_file_means_the_defaults() {
        let defaults = Settings { turn_on_at: 100, dims: false };
        for text in ["", "TurnOnAt=5", "[EnergySaver", "[EnergySaver]\nTurnOnAt=\n=\nLowerBrightness", "[Other]\nTurnOnAt=0"] {
            assert_eq!(Settings::parse(text), defaults, "{text}");
        }
        assert_eq!(Settings::parse("[EnergySaver]\nTurnOnAt=-3\n").turn_on_at, 0);
        assert_eq!(Settings::parse("[EnergySaver]\nTurnOnAt=20\nLowerBrightness=true\n[X]\nTurnOnAt=50"),
                   Settings { turn_on_at: 20, dims: true });
    }
}
