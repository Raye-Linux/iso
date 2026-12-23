// SPDX-License-Identifier: GPL-3.0-or-later
//! One file per kind of problem. The order counts: what others need first.
mod boot;
pub mod clock;
mod disk;
mod network;
mod packages;
mod printer;
mod session;

pub use super::Check;

pub use boot::FULL as BOOT;
pub use clock::WRONG as CLOCK;
pub use disk::{NEARLY_FULL, READ_ONLY};
pub use network::{NO_NAMES as NAMES, STOPPED as NETWORK};
pub use packages::CUT as PACKAGES;
pub use printer::STUCK as PRINTER;
pub use session::{SOUND, TASKBAR};

pub const SYSTEM: [Check; 8] = [READ_ONLY, NEARLY_FULL, NETWORK, NAMES, CLOCK, PACKAGES, BOOT, PRINTER];
pub const SESSION: [Check; 2] = [TASKBAR, SOUND];
