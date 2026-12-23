// SPDX-License-Identifier: GPL-3.0-or-later
use crate::care::pc::Pc;
use crate::care::Check;

/// One print that went wrong stops the printer, and nothing prints any more.
pub const STUCK: Check = Check {
    code: "RAYE-PRN-01",
    see: |pc| died(pc) || !stuck(pc).is_empty(),
    repair: Some(|pc, _| {
        if pc.unit(PRINTING).failed() {
            pc.start_again(PRINTING);
        }
        for printer in stuck(pc) {
            pc.run("cupsenable", &[&printer], 20);
        }
    }),
    restore_point: |_| false,
    quiet: false,
};

const PRINTING: &str = "cups.service";

/// Its socket starts it: that one says whether printing is on.
fn died(pc: &Pc) -> bool {
    pc.unit(PRINTING).failed() && [PRINTING, "cups.socket"].iter().any(|unit| pc.unit(unit).wanted())
}

fn stuck(pc: &Pc) -> Vec<String> {
    // asking starts it: not on a PC that prints nothing
    if !pc.unit(PRINTING).active() {
        return Vec::new();
    }
    stopped_by_itself(&pc.run("lpstat", &["-p"], 20).unwrap_or_default())
}

/// How CUPS itself says why it stopped a printer. Any other reason is from a
/// person ("Paused", "wrong toner"), and that printer stays as it is.
const FAULTS: [&str; 3] = ["Printer stopped due to", "Backend ", "Filter "];

/// "printer NAME disabled since DATE -" and the reason on the next line.
fn stopped_by_itself(said: &str) -> Vec<String> {
    let mut found = Vec::new();
    let mut lines = said.lines().peekable();
    while let Some(line) = lines.next() {
        let mut words = line.split(' ');
        let (Some("printer"), Some(name), Some("disabled")) = (words.next(), words.next(), words.next()) else { continue };
        let reason = lines.peek().filter(|next| next.starts_with(['\t', ' '])).map_or("", |next| next.trim());
        let plain = name.chars().all(|c| c.is_ascii_alphanumeric() || "_.@-".contains(c)) && !name.starts_with('-');
        if plain && FAULTS.iter().any(|fault| reason.starts_with(fault)) {
            found.push(name.to_owned());
        }
    }
    found
}
