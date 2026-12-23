// SPDX-License-Identifier: GPL-3.0-or-later
use crate::care::pc::{now, Pc};
use crate::care::Check;
use std::fs;
use std::os::unix::fs::MetadataExt;

/// Websites refuse a PC whose clock is wrong. "Set the time automatically"
/// turned off leaves the unit disabled: then the clock is the person's.
pub const WRONG: Check = Check {
    code: "RAYE-TIME-01",
    see: |pc| CLOCKS.iter().any(|unit| pc.died(unit)) || (before_raye(pc) && keeper(pc).is_some()),
    repair: Some(|pc, _| {
        if let Some(unit) = keeper(pc) {
            pc.start_again(unit);
        }
    }),
    restore_point: |_| false,
    quiet: false,
};

const CLOCKS: [&str; 2] = ["chrony.service", "systemd-timesyncd.service"];

/// The one that sets this PC's clock.
fn keeper(pc: &Pc) -> Option<&'static str> {
    CLOCKS.into_iter().find(|unit| {
        let unit = pc.unit(unit);
        unit.wanted() && (unit.active() || unit.failed())
    })
}

/// Today is before the day this Raye was made: an empty clock battery.
pub fn before_raye(pc: &Pc) -> bool {
    fs::metadata(pc.path("usr/lib/os-release")).is_ok_and(|made| i64::try_from(now()).is_ok_and(|now| now < made.mtime()))
}
