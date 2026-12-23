// SPDX-License-Identifier: GPL-3.0-or-later
//! What must not be closed when the memory runs out.
//!
//! systemd-oomd closes a program when everything waits for memory, before the
//! PC freezes. It only looks at the person's programs (app.slice), so the
//! desktop, the window manager and Raye's own updates are never in its reach,
//! and the helpers in there are left out by service.d. Two programs are marked
//! to be left alone: a game that is being played (raye-game-watch) and a
//! terminal in which packages are being installed (`raye-oom-guard on|off`,
//! run by dpkg's hooks as root).
use crate::sys;
use std::ffi::OsString;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

/// systemd's own mark (ManagedOOMPreference=omit).
const MARK: &str = "user.oomd_omit";

/// The folder of the program `pid` belongs to; None outside app.slice, where
/// nothing is closed anyway.
pub fn program(proc: &Path, cgroups: &Path, pid: &str) -> Option<PathBuf> {
    let text = fs::read_to_string(proc.join(pid).join("cgroup")).ok()?;
    let inside = text.lines().find_map(|l| l.strip_prefix("0::/"))?;
    let (_, below) = inside.split_once("/app.slice/")?;
    (!below.is_empty() && !inside.split('/').any(|part| part == "..")).then(|| cgroups.join(inside))
}

/// Marks a program, or takes the mark away. A program that ended is fine.
pub fn leave_alone(program: &Path, on: bool) {
    if let Err(error) = sys::set_mark(program, MARK, on.then_some("1")) {
        if program.is_dir() {
            eprintln!("raye-oom-guard: {}: {error}", program.display());
        }
    }
}

pub fn main(args: &[OsString]) -> ExitCode {
    let on = match args.first().and_then(|a| a.to_str()) {
        Some("on") => true,
        Some("off") => false,
        _ => {
            eprintln!("usage: raye-oom-guard on|off");
            return ExitCode::from(2);
        }
    };
    if let Some(program) = program(Path::new("/proc"), Path::new("/sys/fs/cgroup"), "self") {
        leave_alone(&program, on);
    }
    ExitCode::SUCCESS
}

#[cfg(test)]
mod tests {
    use super::*;

    fn found(cgroup: &str) -> Option<PathBuf> {
        let test = std::thread::current().name().unwrap_or("t").replace(':', "-");
        let proc = std::env::temp_dir().join(format!("raye-oom-{}-{test}", std::process::id()));
        fs::create_dir_all(proc.join("7")).unwrap();
        fs::write(proc.join("7/cgroup"), cgroup).unwrap();
        let answer = program(&proc, Path::new("/cg"), "7");
        fs::remove_dir_all(&proc).unwrap();
        answer
    }

    const USER: &str = "user.slice/user-1000.slice/user@1000.service";

    #[test]
    fn a_game_is_found_by_its_program_folder() {
        assert_eq!(
            found(&format!("0::/{USER}/app.slice/app-steam@1.service\n")),
            Some(PathBuf::from(format!("/cg/{USER}/app.slice/app-steam@1.service")))
        );
    }

    #[test]
    fn the_desktop_and_the_system_need_no_mark() {
        assert_eq!(found(&format!("0::/{USER}/session.slice/plasma-plasmashell.service\n")), None);
        assert_eq!(found("0::/system.slice/raye-update.service\n"), None);
        assert_eq!(found(&format!("0::/{USER}/app.slice\n")), None);
    }

    #[test]
    fn a_path_that_climbs_out_is_refused() {
        assert_eq!(found(&format!("0::/{USER}/app.slice/../../x\n")), None);
    }
}
