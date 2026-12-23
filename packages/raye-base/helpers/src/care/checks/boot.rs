// SPDX-License-Identifier: GPL-3.0-or-later
use super::packages::install_runs;
use crate::care::pc::Pc;
use crate::care::Check;
use std::fs;

/// The next kernel would not fit on the small disk part the PC starts from.
/// raye-kernel-clean decides which old ones may go.
pub const FULL: Check = Check {
    code: "RAYE-BOOT-01",
    // an update that runs needs its room for a moment only
    see: |pc| !install_runs(pc) && no_room(pc),
    repair: Some(|pc, _| pc.run_apart("raye-care-boot", &["/usr/libexec/raye-kernel-clean", "--before-install"])),
    restore_point: |_| true,
    quiet: false,
};

fn no_room(pc: &Pc) -> bool {
    let mounts = pc.read("proc/1/mounts");
    if !mounts.lines().any(|line| line.split(' ').nth(1) == Some("/boot")) {
        return false;
    }
    let biggest = |start: &str| {
        let files = fs::read_dir(pc.path("boot")).into_iter().flatten().flatten();
        files
            .filter(|f| f.file_name().to_string_lossy().starts_with(start))
            .filter_map(|f| f.metadata().ok().filter(|m| m.is_file()).map(|m| m.len()))
            .max()
            .unwrap_or(0)
    };
    let next = biggest("vmlinuz-") + biggest("initrd.img-");
    pc.space("/boot").is_some_and(|(free, _)| free < next + next / 10)
}
