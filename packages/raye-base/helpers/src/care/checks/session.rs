// SPDX-License-Identifier: GPL-3.0-or-later
use crate::care::pc::Pc;
use crate::care::Check;
use std::{env, fs};

const SOUND_PARTS: [&str; 3] = ["pipewire.service", "pipewire-pulse.service", "wireplumber.service"];
const SHELL: &str = "plasma-plasmashell.service";

pub const SOUND: Check = Check {
    code: "RAYE-SND-01",
    see: |pc| SOUND_PARTS.iter().any(|part| pc.died(part)),
    repair: Some(|pc, _| SOUND_PARTS.iter().filter(|part| pc.unit(part).failed()).for_each(|part| pc.start_again(part))),
    restore_point: |_| false,
    quiet: false,
};

/// systemd starts the taskbar again by itself; it failed for good when that
/// did not help either.
pub const TASKBAR: Check = Check {
    code: "RAYE-DESK-01",
    // at sign-out everything ends: nothing to bring back
    see: |pc| pc.unit("graphical-session.target").active() && pc.died(SHELL),
    repair: Some(|pc, tried| {
        if tried > 0 {
            forget_prepared_screens(pc);
        }
        pc.start_again(SHELL);
    }),
    restore_point: |_| false,
    quiet: false,
};

/// The screens it prepared for a faster start: damaged ones stop it each
/// time, and it makes them again.
fn forget_prepared_screens(pc: &Pc) {
    let home = env::var_os("HOME").filter(|h| !h.is_empty());
    let Some(home) = home.map(|h| pc.path(h.to_string_lossy().trim_start_matches('/'))) else { return };
    let _ = fs::remove_dir_all(home.join(".cache/plasmashell/qmlcache"));
}
