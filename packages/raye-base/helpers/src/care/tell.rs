// SPDX-License-Identifier: GPL-3.0-or-later
//! Turns the codes of what is not repaired into a message on the screen.
use super::notes::{lines, recent, write, Notes};
use super::pc::{now, Pc};
use super::words::{self, Message};
use std::os::unix::process::CommandExt;
use std::process::{Command, ExitCode};

const HELPER: &str = "/usr/libexec/raye-helper";
/// Long enough to read it and to photograph the code, in milliseconds.
const ON_SCREEN: u32 = 30_000;

/// Shows what is open and was not said lately. Each message waits for its
/// button in a unit of its own, gone with the message.
pub fn tell(pc: &Pc) {
    let file = pc.person().join("told");
    // a disk that saves nothing any more is one of the things to say
    let spare = pc.sign_in().join("told");
    let mut told = lines(&file);
    told.extend(lines(&spare));
    let system = Notes::system(pc);
    let open = system.open().into_iter().chain(Notes::session(pc).open()).map(|code| (code, String::new()));
    for (code, when) in open.chain(system.done()) {
        // the list of messages is the list of codes: nothing else gets on
        let Some(message) = words::find(&code) else { continue };
        let said = |line: &Vec<String>| line.first() == Some(&code);
        if told.iter().any(|line| said(line) && line.get(1).is_some_and(|when| recent(when, message.hours * 3600))) {
            continue;
        }
        told.retain(|line| !said(line));
        told.push(vec![code.clone(), now().to_string()]);
        // first noted, then shown: never the same one again and again
        if write(&file, &told).is_err() && write(&spare, &told).is_err() {
            return;
        }
        let mut show = vec!["--user", "--quiet", "--collect", "--", HELPER, "raye-care", "show", message.code];
        // a number, or nothing
        if when.parse::<u64>().is_ok() {
            show.push(&when);
        }
        pc.run("systemd-run", &show, 20);
    }
}

/// "22/12/26 23:36" as the person's language writes it.
fn in_words(when: &str) -> String {
    let date = when.parse::<u64>().ok().and_then(|when| {
        Command::new("/usr/bin/date").args(["-d", &format!("@{when}"), "+%x %H:%M"]).output().ok()
    });
    date.map(|out| String::from_utf8_lossy(&out.stdout).trim().to_owned()).unwrap_or_default()
}

/// The body with its date; a date that is not known is not left blank.
fn filled(body: &str, when: &str, french: bool) -> String {
    match (when.is_empty(), french) {
        (false, _) => body.replace("{when}", when),
        (true, false) => body.replace("{when}", "an earlier day"),
        (true, true) => body.replace("au {when}", "à un jour précédent"),
    }
}

pub fn show(code: &str, when: &str) -> ExitCode {
    let Some(message) = words::find(code) else { return ExitCode::from(2) };
    let text = message.text(words::french());
    let body = format!("{}\n{}", filled(text.body, &in_words(when), words::french()), message.code);
    let answer = if message.window { window(message, text, &body) } else { notice(message, text, &body) };
    let page = match answer.as_deref() {
        Some("do") => message.page,
        Some("details") => words::HISTORY_PAGE,
        _ => return ExitCode::SUCCESS,
    };
    let error = Command::new("/usr/bin/raye-settings").args(["--page", page]).exec();
    eprintln!("raye-care: Settings could not be opened: {error}");
    ExitCode::FAILURE
}

fn notice(message: &Message, text: &words::Text, body: &str) -> Option<String> {
    let mut ask = Command::new("/usr/bin/notify-send");
    ask.args(["--app-name=Raye", "--wait", &format!("--expire-time={ON_SCREEN}"), &format!("--icon={}", message.icon), &format!("--action=do={}", text.button)]);
    if message.page != words::HISTORY_PAGE {
        ask.arg(format!("--action=details={}", if words::french() { "Détails" } else { "Details" }));
    }
    let done = ask.args(["--", text.title, body]).output().ok()?;
    Some(String::from_utf8_lossy(&done.stdout).trim().to_owned())
}

/// Without the taskbar there is nobody to draw a notice.
fn window(message: &Message, text: &words::Text, body: &str) -> Option<String> {
    let close = if words::french() { "Fermer" } else { "Close" };
    let done = Command::new("/usr/bin/kdialog")
        .args(["--title", text.title, "--icon", message.icon, "--yes-label", text.button, "--no-label", close])
        .args(["--yesno", body])
        .status()
        .ok()?;
    done.success().then(|| "do".to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_body_never_shows_a_hole_for_the_date() {
        let message = words::find("RAYE-START-02").unwrap();
        for french in [false, true] {
            let body = message.text(french).body;
            assert!(filled(body, "22/12/26 23:55", french).contains("22/12/26 23:55"));
            let unknown = filled(body, "", french);
            assert!(!unknown.contains('{') && (unknown.contains("an earlier day") || unknown.contains("à un jour précédent")), "{unknown}");
        }
    }
}
