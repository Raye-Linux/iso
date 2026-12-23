// SPDX-License-Identifier: GPL-3.0-or-later
//! Raye's background helpers in one program, each under its own name in
//! /usr/libexec (a link to this file): the name it is started by, or the
//! first word after "raye-helper", says which one runs.
mod care;
mod energy_saver;
mod game_watch;
mod light_mode;
mod notices_watch;
mod oom_guard;
mod shader_cache;
mod sys;

use std::ffi::OsString;
use std::path::Path;
use std::process::ExitCode;

fn main() -> ExitCode {
    let mut args: Vec<OsString> = std::env::args_os().collect();
    let base = |arg: &OsString| {
        Path::new(arg)
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default()
    };
    let mut name = args.first().map(base).unwrap_or_default();
    if name == "raye-helper" {
        args.remove(0);
        name = args.first().map(base).unwrap_or_default();
    }
    match name.as_str() {
        "raye-light-mode" => light_mode::main(Path::new(&args[0]), &args[1..]),
        "raye-care" => care::main(&args[1..]),
        "raye-energy-saver" => energy_saver::main(&args[1..]),
        "raye-game-watch" => game_watch::main(&args[1..]),
        "raye-oom-guard" => oom_guard::main(&args[1..]),
        "60-raye-shader-cache" => shader_cache::main(),
        "raye-notices-watch" => notices_watch::main(&args[1..]),
        _ => {
            eprintln!("raye-helper: unknown helper '{name}'");
            ExitCode::from(2)
        }
    }
}
