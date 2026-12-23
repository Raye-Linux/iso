// SPDX-License-Identifier: GPL-3.0-or-later
use crate::care::pc::Pc;
use crate::care::Check;

/// Earlier than raye-notices (2 GB, 5 %): old downloads go before the person
/// is asked to clean up. raye-notices has the message.
pub const NEARLY_FULL: Check = Check {
    code: "RAYE-DISK-01",
    see: |pc| pc.space("/").is_some_and(|(free, total)| nearly_full(free, total)) && pc.unit("raye-cleanup.timer").wanted(),
    repair: Some(|pc, _| pc.start("raye-cleanup.service", 1800)),
    restore_point: |_| false,
    quiet: true,
};

fn nearly_full(free: u64, total: u64) -> bool {
    const GIB: u64 = 1 << 30;
    // a share alone would call 130 GB on a big disk nearly nothing
    total > 0 && (free < 3 * GIB || (free < 20 * GIB && free < total / 100 * 7))
}

/// The system stops writing to a disk with errors. Never written to here:
/// that could cost files.
pub const READ_ONLY: Check =
    Check { code: "RAYE-DISK-02", see: turned_read_only, repair: None, restore_point: |_| false, quiet: false };

fn turned_read_only(pc: &Pc) -> bool {
    // of the first process: the unit of raye-care may see its own mounts
    let mounts = pc.read("proc/1/mounts");
    let fstab = pc.read("etc/fstab");
    ["/", "/home"].iter().any(|place| read_only(&mounts, place) && !read_only(&fstab, place))
}

/// The last line about a place is the one that holds.
fn read_only(table: &str, place: &str) -> bool {
    table
        .lines()
        .map(|line| line.split_whitespace().collect::<Vec<_>>())
        .rfind(|line| line.len() > 3 && line[1] == place && line[2] != "overlay")
        .is_some_and(|line| line[3].split(',').any(|option| option == "ro"))
}
