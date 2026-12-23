// SPDX-License-Identifier: GPL-3.0-or-later
//! Room for the shaders of several games, on a disk that has it.
//!
//! Mesa keeps 1 GB of compiled shaders for all programs together, and
//! NVIDIA's driver has a limit of its own: with a few big games installed,
//! one throws out the shaders of the other, which are then compiled again
//! while playing. systemd runs this at sign-in and gives what it prints to
//! every program of the person. On a disk with little free space it prints
//! nothing and the drivers keep their own limits.
use crate::sys;
use std::path::PathBuf;
use std::process::ExitCode;

const GIB: u64 = 1 << 30;
/// The new limit, and the free space it needs: ten times as much.
const ROOMY: u64 = 4 * GIB;
const NEEDED: u64 = 10 * ROOMY;
const MESA: &str = "MESA_SHADER_CACHE_MAX_SIZE";
const NVIDIA: &str = "__GL_SHADER_DISK_CACHE_SIZE";

/// The lines for a disk with `free` bytes left; a limit the person chose
/// already (`chosen`) is not touched.
fn lines(free: u64, chosen: impl Fn(&str) -> bool) -> String {
    if free < NEEDED {
        return String::new();
    }
    [(MESA, format!("{}G", ROOMY / GIB)), (NVIDIA, ROOMY.to_string())]
        .iter()
        .filter(|(name, _)| !chosen(name))
        .map(|(name, value)| format!("{name}={value}\n"))
        .collect()
}

pub fn main() -> ExitCode {
    let Some(home) = std::env::var_os("HOME").map(PathBuf::from) else { return ExitCode::SUCCESS };
    if let Some((free, _)) = sys::disk_space(&home) {
        print!("{}", lines(free, |name| std::env::var_os(name).is_some()));
    }
    ExitCode::SUCCESS
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_roomy_disk_gets_four_gigabytes_for_both_drivers() {
        assert_eq!(
            lines(200 * GIB, |_| false),
            "MESA_SHADER_CACHE_MAX_SIZE=4G\n__GL_SHADER_DISK_CACHE_SIZE=4294967296\n"
        );
    }

    #[test]
    fn a_disk_with_little_room_keeps_the_limits_of_the_drivers() {
        assert_eq!(lines(40 * GIB - 1, |_| false), "");
        assert_eq!(lines(0, |_| false), "");
    }

    #[test]
    fn a_limit_the_person_chose_stays() {
        assert_eq!(lines(200 * GIB, |name| name == MESA), "__GL_SHADER_DISK_CACHE_SIZE=4294967296\n");
    }
}
