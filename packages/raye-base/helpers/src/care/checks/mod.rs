// SPDX-License-Identifier: GPL-3.0-or-later
//! One file per kind of problem. The order counts: what others need first.
mod boot;
pub mod clock;
mod disk;
mod network;
mod packages;
mod printer;
mod session;

use super::Check;

pub const PACKAGES: Check = packages::CUT;
pub const SYSTEM: [Check; 8] = [
    disk::READ_ONLY,
    disk::NEARLY_FULL,
    network::STOPPED,
    network::NO_NAMES,
    clock::WRONG,
    packages::CUT,
    boot::FULL,
    printer::STUCK,
];
pub const SESSION: [Check; 2] = [session::TASKBAR, session::SOUND];
