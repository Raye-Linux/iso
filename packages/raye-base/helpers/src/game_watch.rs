// SPDX-License-Identifier: GPL-3.0-or-later
//! Hands every game that starts to GameMode, which then runs the PC for the
//! game until it ends (gamemode.ini, raye-game-start). GameMode itself
//! notices a game that ends or crashes within 5 seconds.
//!
//! What counts as a game:
//!   Steam      the "reaper SteamLaunch AppId=N" process Steam runs each
//!              game under, Flatpak or not
//!   the Store  a running Flatpak whose Start entry is in the Game category,
//!              except the launchers (their games are found on their own)
//!   Windows    the programs of a space raye-run-windows marks as a game
//!              (its profile, or Settings), not the layer's own services
//!              nor, for a launcher, the launcher itself
//!   Roblox     the player Quadra starts under Rosemary ("<rosemary>
//!              .../RobloxPlayer.app"), from the Store's AppImage or Flatpak;
//!              Quadra itself is a launcher
//!   Horizon    the horizon-client process started by the Horizon AppImage
//! The person's choices are in ~/.config/raye/game-mode.conf (game-mode.sh).
//! Games are listed for Settings in ~/.local/state/raye/game-mode/games.
//!
//!   raye-game-watch           runs until the session ends
//!   raye-game-watch --once    looks once (tests)
//!
//! /proc is searched every two seconds, and only while Steam, a Windows
//! program, an AppImage or Quadra's Flatpak runs. Otherwise the program
//! sleeps until one of them starts.
use crate::oom_guard;
use crate::sys::{self, Target, Waiter};
use std::collections::BTreeSet;
use std::ffi::OsString;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};
use std::time::{Duration, SystemTime};

const GAMEMODE: &str = "com.feralinteractive.GameMode";
/// The Common Redistributables Steam installs before a game's first start.
const STEAM_TOOLS: &[&str] = &["228980"];
const STEAM: &str = "com.valvesoftware.Steam";
const QUADRA: &str = "org.quadrahq.Quadra";
const LAUNCHERS: &[&str] = &[
    STEAM,
    "com.heroicgameslauncher.hgl",
    "net.lutris.Lutris",
    "com.usebottles.bottles",
    "io.itch.itch",
    QUADRA,
];
const LISTED_GAMES: usize = 40;
/// A launcher may start its game and quit: the search goes on this long.
const WINDOWS_LINGER: Duration = Duration::from_secs(60);
/// Several files appear when a program starts: one look for all of them.
const SETTLE: Duration = Duration::from_millis(300);
/// A look while nothing happens, should an event ever be missed.
const IDLE_LOOK: Duration = Duration::from_secs(60);

struct Paths {
    proc: PathBuf,
    cgroups: PathBuf,
    flatpaks: PathBuf,
    runtime: PathBuf,
    conf: PathBuf,
    state: PathBuf,
    exports: Vec<PathBuf>,
    steam_pids: Vec<PathBuf>,
    steam_libs: Vec<PathBuf>,
    busctl: String,
    systemctl: String,
}

fn var(name: &str) -> Option<String> {
    std::env::var(name).ok().filter(|v| !v.is_empty())
}

fn words(text: &str) -> Vec<PathBuf> {
    text.split_whitespace().map(PathBuf::from).collect()
}

impl Paths {
    fn from_env() -> Self {
        let home = PathBuf::from(var("HOME").unwrap_or_else(|| "/".into()));
        let list = |name: &str, defaults: &[&str]| match var(name) {
            Some(text) => words(&text),
            // join leaves an absolute path as it is
            None => defaults.iter().map(|d| home.join(d)).collect(),
        };
        let base = |name: &str, default: &str| var(name).map_or_else(|| home.join(default), PathBuf::from);
        let xrt = var("RAYE_GAME_XDG_RUNTIME")
            .or_else(|| var("XDG_RUNTIME_DIR"))
            .unwrap_or_else(|| format!("/run/user/{}", sys::uid()));
        let xrt = PathBuf::from(xrt);
        Paths {
            proc: var("RAYE_GAME_PROC").unwrap_or_else(|| "/proc".into()).into(),
            cgroups: var("RAYE_GAME_CGROUPS").unwrap_or_else(|| "/sys/fs/cgroup".into()).into(),
            flatpaks: xrt.join(".flatpak"),
            runtime: xrt.join("raye-game-mode"),
            conf: var("RAYE_GAME_CONF")
                .map_or_else(|| base("XDG_CONFIG_HOME", ".config").join("raye/game-mode.conf"), PathBuf::from),
            state: var("RAYE_GAME_STATE")
                .map_or_else(|| base("XDG_STATE_HOME", ".local/state").join("raye/game-mode"), PathBuf::from),
            exports: list(
                "RAYE_GAME_FLATPAK_EXPORTS",
                &[
                    ".local/share/flatpak/exports/share/applications",
                    "/var/lib/flatpak/exports/share/applications",
                ],
            ),
            steam_pids: list("RAYE_GAME_STEAM_PIDFILES", &[".steam/steam.pid"]),
            steam_libs: list(
                "RAYE_GAME_STEAM_LIBS",
                &[
                    ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps",
                    ".local/share/Steam/steamapps",
                    ".steam/steam/steamapps",
                ],
            ),
            busctl: var("RAYE_GAME_BUSCTL").unwrap_or_else(|| "busctl".into()),
            systemctl: var("RAYE_GAME_SYSTEMCTL").unwrap_or_else(|| "systemctl".into()),
        }
    }

    fn alive(&self, pid: &str) -> bool {
        !pid.is_empty() && pid.bytes().all(|b| b.is_ascii_digit()) && self.proc.join(pid).is_dir()
    }
}

fn text(path: &Path) -> Option<String> {
    fs::read(path).ok().map(|b| String::from_utf8_lossy(&b).into_owned())
}

/// Written beside the file, then put in its place: a reader never sees half.
fn replace(path: &Path, content: &str) {
    let mut new = path.as_os_str().to_owned();
    new.push(".new");
    if let Err(error) = fs::write(&new, content).and_then(|()| fs::rename(&new, path)) {
        eprintln!("raye-game-watch: {}: {error}", path.display());
    }
}

/// The arguments or the environment of a process, one per line.
fn lines_of(raw: &[u8]) -> String {
    String::from_utf8_lossy(raw).replace('\0', "\n")
}

fn contains(haystack: &[u8], needle: &str) -> bool {
    haystack.windows(needle.len()).any(|w| w == needle.as_bytes())
}

fn base_name(path: &str) -> &str {
    path.rsplit('/').next().unwrap_or(path)
}

/// The value of the first `key` in a group of a .desktop-like file.
fn ini_value<'a>(content: &'a str, group: &str, key: &str) -> Option<&'a str> {
    let mut inside = false;
    content.lines().find_map(|line| {
        if line.starts_with('[') {
            inside = line == group;
        }
        inside.then(|| line.strip_prefix(key)?.strip_prefix('=')).flatten().filter(|v| !v.is_empty())
    })
}

/// The number after "child-pid": in bwrapinfo.json.
fn child_pid(json: &str) -> Option<String> {
    let rest = json.split_once("\"child-pid\"")?.1.trim_start().strip_prefix(':')?.trim_start();
    let digits: String = rest.chars().take_while(char::is_ascii_digit).collect();
    (!digits.is_empty()).then_some(digits)
}

/// The game's name in Steam's appmanifest: a line `"name"  "Dota 2"`.
fn manifest_name(acf: &str) -> Option<String> {
    acf.lines().find_map(|line| {
        let rest = line.trim().strip_prefix("\"name\"")?.trim_start();
        Some(rest.strip_prefix('"')?.strip_suffix('"')?.to_owned())
    })
}

#[derive(Clone, PartialEq, Default)]
struct Choices {
    enabled: bool,
    on: Vec<String>,
    off: Vec<String>,
}

impl Choices {
    fn parse(content: &str) -> Self {
        let mut choices = Choices { enabled: true, ..Choices::default() };
        let list = |v: &str| v.split_whitespace().map(str::to_owned).collect();
        for (key, value) in content.lines().filter_map(|l| l.split_once('=')) {
            match key {
                "enabled" if value == "false" => choices.enabled = false,
                "on" => choices.on = list(value),
                "off" => choices.off = list(value),
                _ => {}
            }
        }
        choices
    }

    fn wants(&self, key: &str, kind: &str) -> bool {
        let listed = |list: &[String]| list.iter().any(|k| k == key);
        if !self.enabled || listed(&self.off) {
            return false;
        }
        !key.starts_with("windows:") || matches!(kind, "yes" | "launcher") || listed(&self.on)
    }
}

/// A game handed to GameMode, kept in a file so a restart knows it.
#[derive(Clone, PartialEq)]
struct Entry {
    pid: String,
    key: String,
    kind: String,
}

impl Entry {
    fn parse(word: &str) -> Option<Self> {
        let (pid, rest) = word.split_once('|')?;
        let (key, kind) = rest.rsplit_once('|')?;
        Some(Entry { pid: pid.into(), key: key.into(), kind: kind.into() })
    }
}

struct Watcher {
    paths: Paths,
    choices: Option<Choices>,
    mine: Vec<Entry>,
    /// processes already looked at
    known: BTreeSet<String>,
    /// Flatpak instances already looked at
    instances: BTreeSet<String>,
    /// a process of each running Steam from the Store
    sandboxes: BTreeSet<String>,
    /// programs with a game in them, left alone when the memory runs out
    guarded: BTreeSet<PathBuf>,
}

impl Watcher {
    fn new(paths: Paths) -> Self {
        if let Err(error) = fs::create_dir_all(&paths.runtime) {
            eprintln!("raye-game-watch: {}: {error}", paths.runtime.display());
        }
        let saved = text(&paths.runtime.join("watch")).unwrap_or_default();
        let mine = saved.lines().next().unwrap_or("").split_whitespace().filter_map(Entry::parse).collect();
        Watcher {
            paths,
            choices: None,
            mine,
            known: BTreeSet::new(),
            instances: BTreeSet::new(),
            sandboxes: BTreeSet::new(),
            guarded: BTreeSet::new(),
        }
    }

    fn wanted(&self, key: &str, kind: &str) -> bool {
        self.choices.as_ref().is_some_and(|c| c.wants(key, kind))
    }

    fn save(&self) {
        let line: String = self.mine.iter().map(|e| format!(" {}|{}|{}", e.pid, e.key, e.kind)).collect();
        replace(&self.paths.runtime.join("watch"), &format!("{line}\n"));
    }

    fn keep(&mut self, keep: Vec<Entry>) {
        if keep != self.mine {
            self.mine = keep;
            self.save();
        }
    }

    /// A game being played is not what systemd-oomd closes when the memory
    /// runs out; once its last game ended, a program is like any other.
    fn guard(&mut self) {
        let playing: BTreeSet<PathBuf> = self
            .mine
            .iter()
            .filter_map(|e| oom_guard::program(&self.paths.proc, &self.paths.cgroups, &e.pid))
            .collect();
        for program in playing.difference(&self.guarded) {
            oom_guard::leave_alone(program, true);
        }
        for program in self.guarded.difference(&playing) {
            oom_guard::leave_alone(program, false);
        }
        self.guarded = playing;
    }

    fn gamemode(&self, method: &str, pid: &str) -> Option<String> {
        let me = std::process::id().to_string();
        let done = Command::new(&self.paths.busctl)
            .args(["--user", "--timeout=3", "call", GAMEMODE, "/com/feralinteractive/GameMode", GAMEMODE])
            .args([method, "ii", &me, pid])
            .stdin(Stdio::null())
            .stderr(Stdio::null())
            .output()
            .ok()?;
        Some(String::from_utf8_lossy(&done.stdout).trim_end().to_owned())
    }

    /// Settings lists the games played here, the last one played at the end.
    fn remember(&self, key: &str, name: &str) {
        if let Err(error) = fs::create_dir_all(&self.paths.state) {
            eprintln!("raye-game-watch: {}: {error}", self.paths.state.display());
            return;
        }
        let file = self.paths.state.join("games");
        let old = text(&file).unwrap_or_default();
        let others: Vec<&str> =
            old.lines().filter(|l| l.split_once('\t').is_none_or(|(k, _)| k != key)).collect();
        let kept = &others[others.len().saturating_sub(LISTED_GAMES - 1)..];
        let mut content: String = kept.iter().map(|l| format!("{l}\n")).collect();
        content.push_str(&format!("{key}\t{name}\n"));
        replace(&file, &content);
    }

    /// False while GameMode is not there: the process is looked at again.
    fn handover(&mut self, pid: &str, key: &str, kind: &str, name: &str) -> bool {
        if self.gamemode("RegisterGameByPID", pid).as_deref() != Some("i 0") {
            return false;
        }
        self.mine.push(Entry { pid: pid.into(), key: key.into(), kind: kind.into() });
        self.save();
        self.remember(key, name);
        true
    }

    /// Hands over a process that is wanted, once.
    fn offer(&mut self, pid: &str, key: &str, kind: &str, name: &str) {
        self.known.insert(pid.to_owned());
        if self.wanted(key, kind) && !self.handover(pid, key, kind, name) {
            self.known.remove(pid);
        }
    }

    /// The file is read every time: a change made in Settings while a game
    /// runs counts at once.
    fn reread(&mut self) {
        let choices = Choices::parse(&text(&self.paths.conf).unwrap_or_default());
        if self.choices.as_ref() == Some(&choices) {
            return;
        }
        self.choices = Some(choices);
        // what is no longer wanted goes back to GameMode now
        let (keep, back): (Vec<Entry>, Vec<Entry>) =
            self.mine.iter().cloned().partition(|e| self.wanted(&e.key, &e.kind));
        for entry in back {
            self.gamemode("UnregisterGameByPID", &entry.pid);
        }
        self.keep(keep);
        self.known.clear();
    }

    fn tidy(&mut self) {
        let keep = self.mine.iter().filter(|e| self.paths.alive(&e.pid)).cloned().collect();
        self.keep(keep);
        let paths = &self.paths;
        self.known.retain(|pid| paths.alive(pid));
        self.sandboxes.retain(|pid| paths.alive(pid));
    }

    /// The processes not looked at yet whose `file` names one of `needles`.
    fn search(&self, file: &str, needles: &[&str]) -> Vec<(String, Vec<u8>)> {
        let Ok(folder) = fs::read_dir(&self.paths.proc) else { return Vec::new() };
        folder
            .flatten()
            .filter_map(|e| e.file_name().into_string().ok())
            .filter(|pid| pid.bytes().all(|b| b.is_ascii_digit()))
            .filter(|pid| !self.known.contains(pid) && !self.mine.iter().any(|e| e.pid == *pid))
            .filter_map(|pid| {
                let raw = fs::read(self.paths.proc.join(&pid).join(file)).ok()?;
                needles.iter().any(|n| contains(&raw, n)).then_some((pid, raw))
            })
            .collect()
    }

    fn steam_runs(&self) -> bool {
        !self.sandboxes.is_empty()
            || self.paths.steam_pids.iter().any(|f| {
                text(f).is_some_and(|t| self.paths.alive(t.lines().next().unwrap_or("").trim()))
            })
    }

    fn steam(&mut self) {
        for (pid, raw) in self.search("cmdline", &["SteamLaunch"]) {
            self.known.insert(pid.clone());
            let args = lines_of(&raw);
            if base_name(args.lines().next().unwrap_or("")) != "reaper" {
                continue;
            }
            let id = args.lines().filter_map(|a| a.strip_prefix("AppId=")).next_back().unwrap_or("");
            if id.is_empty() || id == "0" || !id.bytes().all(|b| b.is_ascii_digit()) || STEAM_TOOLS.contains(&id) {
                continue;
            }
            let manifest = format!("appmanifest_{id}.acf");
            let name = self.paths.steam_libs.iter().find_map(|lib| text(&lib.join(&manifest)));
            let name = name.as_deref().and_then(manifest_name).unwrap_or_default();
            self.offer(&pid, &format!("steam:{id}"), "", &name);
        }
    }

    fn running_flatpaks(&self) -> BTreeSet<String> {
        let Ok(folder) = fs::read_dir(&self.paths.flatpaks) else { return BTreeSet::new() };
        folder
            .flatten()
            .filter(|e| e.path().is_dir())
            .filter_map(|e| e.file_name().into_string().ok())
            .filter(|name| !name.starts_with('.'))
            .collect()
    }

    /// True while an instance is still starting.
    fn store(&mut self) -> bool {
        let running = self.running_flatpaks();
        self.instances.retain(|i| running.contains(i));
        let mut starting = false;
        for instance in running {
            if !self.instances.contains(&instance) {
                if self.flatpak(&instance) {
                    self.instances.insert(instance);
                } else {
                    starting = true;
                }
            }
        }
        starting
    }

    /// False when the instance must be looked at again.
    fn flatpak(&mut self, instance: &str) -> bool {
        let folder = self.paths.flatpaks.join(instance);
        let info = text(&folder.join("info")).unwrap_or_default();
        // still starting: bwrap writes its pid a moment later
        let pid = text(&folder.join("bwrapinfo.json")).and_then(|j| child_pid(&j));
        let (Some(app), Some(pid)) = (ini_value(&info, "[Application]", "name"), pid) else { return false };
        if !self.paths.alive(&pid) {
            return true;
        }
        if app == STEAM {
            // Steam from the Store: its pid file holds a pid of its sandbox
            self.sandboxes.insert(pid.clone());
        }
        if LAUNCHERS.contains(&app) {
            return true;
        }
        let entry = format!("{app}.desktop");
        let entry = self.paths.exports.iter().find_map(|e| text(&e.join(&entry))).unwrap_or_default();
        let value = |key| ini_value(&entry, "[Desktop Entry]", key).unwrap_or("");
        let key = format!("app:{app}");
        if !value("Categories").split(';').any(|c| c == "Game") || !self.wanted(&key, "") {
            return true;
        }
        self.handover(&pid, &key, "", value("Name"))
    }

    /// Roblox through Quadra, and Horizon: an AppImage is mounted or Quadra's
    /// Flatpak runs.
    fn native_host(&self) -> bool {
        text(&self.paths.proc.join("mounts")).is_some_and(|m| m.contains("/.mount_"))
            || self.running_flatpaks().iter().any(|i| {
                text(&self.paths.flatpaks.join(i).join("info"))
                    .is_some_and(|info| ini_value(&info, "[Application]", "name") == Some(QUADRA))
            })
    }

    fn natives(&mut self) {
        for (pid, raw) in self.search("cmdline", &["RobloxPlayer.app", "horizon-client"]) {
            let args = lines_of(&raw);
            let player = |a: &str| a.strip_suffix('/').unwrap_or(a).ends_with("/RobloxPlayer.app");
            let (key, name) = if base_name(args.lines().next().unwrap_or("")) == "horizon-client" {
                ("app:dev.playhorizon.Horizon", "Horizon")
            } else if args.lines().any(player) {
                ("app:com.roblox.RobloxPlayer", "Roblox")
            } else {
                // a wrapper may keep its PID when it becomes the player
                continue;
            };
            self.offer(&pid, key, "", name);
        }
    }

    /// raye-run-windows leaves windows/PID for each program it starts; the
    /// search goes on a minute after that process ends.
    fn windows_runs(&self) -> bool {
        let Ok(folder) = fs::read_dir(self.paths.runtime.join("windows")) else { return false };
        let mut found = false;
        for marker in folder.flatten() {
            let ended = !self.paths.alive(&marker.file_name().to_string_lossy());
            let age = marker.metadata().and_then(|m| m.modified()).map(|t| SystemTime::now().duration_since(t));
            if ended && matches!(age, Ok(Ok(age)) if age > WINDOWS_LINGER) {
                // gone already is as good
                let _ = fs::remove_file(marker.path());
            } else {
                found = true;
            }
        }
        found
    }

    fn windows(&mut self) {
        for (pid, environ) in self.search("environ", &["RAYE_GAME_SPACE="]) {
            let Ok(raw) = fs::read(self.paths.proc.join(&pid).join("cmdline")) else { continue };
            let exe = lines_of(&raw).lines().next().unwrap_or("").to_ascii_lowercase();
            if !exe.ends_with(".exe") {
                // the runner and the loader become the program in a moment
                let soon = matches!(base_name(&exe), "sh" | "dash" | "wine" | "wine64") || exe.ends_with("-preloader");
                if !soon {
                    self.known.insert(pid);
                }
                continue;
            }
            self.known.insert(pid.clone());
            if exe.contains("\\windows\\") {
                continue;
            }
            let exe = exe.rsplit('\\').next().unwrap_or(&exe);
            let environ = lines_of(&environ);
            let value = |name: &str| {
                environ.lines().filter_map(|l| l.strip_prefix(name)?.strip_prefix('=')).next_back().unwrap_or("")
            };
            let space = value("RAYE_GAME_SPACE");
            let plain = |b: u8| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-';
            if space.is_empty() || !space.bytes().all(plain) {
                continue;
            }
            if value("RAYE_GAME_IGNORE").split(';').any(|i| i == exe) {
                continue;
            }
            // only these two mean something, and the word goes in a file
            let kind = Some(value("RAYE_GAME_KIND")).filter(|k| matches!(*k, "yes" | "launcher")).unwrap_or("");
            self.offer(&pid, &format!("windows:{space}"), kind, value("RAYE_GAME_NAME"));
        }
    }

    /// One look. True while there is a reason to look again soon.
    fn once(&mut self) -> bool {
        self.reread();
        self.tidy();
        if !self.choices.as_ref().is_some_and(|c| c.enabled) {
            self.guard();
            return false;
        }
        let starting = self.store();
        let steam = self.steam_runs();
        if steam {
            self.steam();
        }
        let windows = self.windows_runs();
        if windows {
            self.windows();
        }
        let native = self.native_host();
        if native {
            self.natives();
        }
        self.guard();
        starting || steam || windows || native || !self.mine.is_empty()
    }

    fn quietly(&self, args: &[&str]) -> bool {
        let command = Command::new(&self.paths.systemctl).args(args).stdin(Stdio::null()).stderr(Stdio::null()).status();
        command.is_ok_and(|s| s.success())
    }

    /// A session that ended in the middle of a game can leave the game
    /// scheduler running: it has nothing to do with this one.
    fn stop_old_scheduler(&self) {
        const SCHEDULER: &str = "raye-game-scheduler.service";
        if !self.quietly(&["--user", "-q", "is-active", "raye-game-mode.service"])
            && self.quietly(&["-q", "is-active", SCHEDULER])
        {
            self.quietly(&["--no-ask-password", "stop", SCHEDULER]);
        }
    }

    fn run(&mut self, interval: Duration) -> ! {
        let paths = &self.paths;
        let mut targets = vec![
            Target::Inside(paths.flatpaks.clone()),
            Target::Inside(paths.runtime.join("windows")),
            Target::File(paths.conf.clone()),
        ];
        targets.extend(paths.steam_pids.iter().cloned().map(Target::File));
        let mut waiter = Waiter::new(targets).with_mounts(&paths.proc.join("mounts"));
        loop {
            let watched = waiter.watch();
            if self.once() || !watched {
                std::thread::sleep(interval);
            } else if waiter.wait(IDLE_LOOK.max(interval)) {
                std::thread::sleep(SETTLE.min(interval));
            }
        }
    }
}

pub fn main(args: &[OsString]) -> ExitCode {
    let mut watcher = Watcher::new(Paths::from_env());
    if args.first().is_some_and(|a| a == "--once") {
        watcher.once();
        return ExitCode::SUCCESS;
    }
    watcher.stop_old_scheduler();
    let interval = var("RAYE_GAME_INTERVAL").and_then(|s| s.parse().ok()).filter(|s: &f64| *s > 0.0 && *s < 3600.0);
    watcher.run(Duration::from_secs_f64(interval.unwrap_or(2.0)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_damaged_file_decides_nothing() {
        assert_eq!(child_pid("{\"child-pid\": }"), None);
        assert_eq!(child_pid("{\"child-pid\""), None);
        assert_eq!(child_pid("{\n  \"child-pid\" : 203\n}").as_deref(), Some("203"));
        assert_eq!(manifest_name("\"name\"\n\"name\" \"\n"), None);
        assert_eq!(manifest_name("\t\"name\"\t\t\"Half \"Life\"\"").as_deref(), Some("Half \"Life\""));
        assert!(Entry::parse("12|steam:570").is_none());
        assert!(Entry::parse("").is_none());
    }

    #[test]
    fn a_value_counts_in_its_own_group_only() {
        let entry = "[Desktop Action x]\nName=No\n[Desktop Entry]\nNames=No\nName=Yes\n";
        assert_eq!(ini_value(entry, "[Desktop Entry]", "Name"), Some("Yes"));
        assert_eq!(ini_value("Name=No", "[Desktop Entry]", "Name"), None);
    }

    #[test]
    fn choices_without_a_file_mean_on() {
        assert!(Choices::parse("").wants("steam:570", ""));
        assert!(!Choices::parse("").wants("windows:notes", ""));
        assert!(Choices::parse("on=windows:notes").wants("windows:notes", ""));
        assert!(!Choices::parse("off=a steam:570").wants("steam:570", ""));
        assert!(Choices::parse("enabled=perhaps\n=\ngarbage").enabled);
    }
}
