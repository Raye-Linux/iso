// SPDX-License-Identifier: GPL-3.0-or-later
use crate::care::pc::Pc;
use crate::care::Check;
use std::fs;
use std::os::unix::fs::symlink;

pub const STOPPED: Check = Check {
    code: "RAYE-NET-02",
    see: |pc| pc.died("NetworkManager.service"),
    repair: Some(|pc, _| pc.start_again("NetworkManager.service")),
    restore_point: |_| false,
    quiet: false,
};

/// Connected, but no website is found: what turns names into addresses
/// stopped, or a removed program (a VPN, often) took its link away.
pub const NO_NAMES: Check = Check {
    code: "RAYE-NET-01",
    see: |pc| pc.died(NAMES) || link_is_gone(pc),
    repair: Some(|pc, _| {
        if pc.unit(NAMES).failed() {
            pc.start_again(NAMES);
        }
        if link_is_gone(pc) {
            put_link_back(pc);
        }
    }),
    restore_point: link_is_gone,
    quiet: false,
};

const NAMES: &str = "systemd-resolved.service";
const LINK: &str = "etc/resolv.conf";
const KEPT: &str = "etc/resolv.conf.before-raye-care";
const TARGET: &str = "../run/systemd/resolve/stub-resolv.conf";

/// Missing, pointing nowhere, or without a single setting. A file with
/// anything in it is somebody's choice.
fn link_is_gone(pc: &Pc) -> bool {
    let empty = match fs::read_to_string(pc.path(LINK)) {
        Ok(text) => text.lines().all(|line| line.trim().is_empty() || line.trim_start().starts_with(['#', ';'])),
        Err(error) => error.kind() == std::io::ErrorKind::NotFound,
    };
    empty && pc.unit(NAMES).wanted()
}

fn put_link_back(pc: &Pc) {
    let link = pc.path(LINK);
    if !pc.path("run/systemd/resolve/stub-resolv.conf").exists() {
        return;
    }
    // what was there stays beside it
    let kept = (0..100)
        .map(|n| pc.path(&if n == 0 { KEPT.to_owned() } else { format!("{KEPT}.{n}") }))
        .find(|name| name.symlink_metadata().is_err());
    let Some(kept) = kept else { return };
    let had = link.symlink_metadata().is_ok();
    if had && fs::rename(&link, &kept).is_err() {
        return;
    }
    if symlink(TARGET, &link).is_err() && had {
        let _ = fs::rename(&kept, &link);
    }
}
