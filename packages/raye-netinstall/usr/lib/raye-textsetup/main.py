#!/usr/bin/python3 -I
# SPDX-License-Identifier: GPL-3.0-or-later
"""Installs Raye Linux from the command line, with Raye Setup's own steps.

  raye-setup-text                    asks everything
  raye-setup-text --answers FILE     asks nothing; the file must hold
                                     "confirm": "install" and name its disk
  raye-setup-text --check FILE       says what would happen, writes nothing
"""
import argparse
import json
import os
import pathlib
import pwd
import subprocess
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import answers  # noqa: E402
import ask  # noqa: E402
import sequence  # noqa: E402
import standin  # noqa: E402

# raye-install-logs keeps Calamares' log on the new disk; ours takes its place
LOG = "/root/.cache/calamares/session.log"
PRIVATE = "/usr/libexec/raye-setup-private"
CODE = os.path.join(answers.PRIVATE, "kernel-code")


class Screen:
    """The log file, and one line that moves."""

    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.file = open(path, "a", encoding="utf-8", buffering=1)
        os.chmod(path, 0o600)
        self.shown = -1

    def log(self, text):
        self.file.write(time.strftime("%Y-%m-%d - %H:%M:%S ") + str(text) + "\n")

    def bar(self, share):
        percent = int(min(max(share, 0), 1) * 100)
        if percent != self.shown:
            self.shown = percent
            print(f"\r    {percent:3d} %", end="", flush=True)

    def line(self, text):
        if self.shown >= 0:
            print()
        self.shown = -1
        print(text, flush=True)
        self.log(text)


def from_file(path):
    with open(path, encoding="utf-8") as f:
        given = json.load(f)
    full = answers.check(given, {entry.pw_name for entry in pwd.getpwall()})
    disk, option = answers.pick(ask.disk_report(), full.get("disk"))
    return full, answers.for_disk_step(disk, option, full["passphrase"], (full["disk"] or {}).get("keep"))


def steps_for(system):
    steps, files = sequence.read()
    steps = sequence.for_net(steps)
    if system != "full":
        steps = [step for step in steps if step not in sequence.DESKTOP_ONLY]
    lost = sequence.missing(steps)
    if lost:
        raise SystemExit("raye-setup-text: missing steps: " + ", ".join(lost))
    return steps, files


def install(full, disk_answer, screen, questions=None):
    """True when Raye is on the disk."""
    steps, files = steps_for(full["system"])
    subprocess.run([PRIVATE, "prepare"], check=True)
    answers.leave(full, disk_answer)
    lib = standin.build(standin.Storage(answers.shared_values(full)), screen.log, screen.bar)
    standin.install(lib)
    lang = full["lang"]
    for at, step in enumerate(steps, 1):
        screen.line(ask.say(lang, "step", at, len(steps), step))
        while True:
            try:
                failed = sequence.run_step(step, lib, files)
            except Exception as error:      # a step's own bug must end in words, not in a trace
                screen.log(repr(error))
                failed = (type(error).__name__, str(error))
            if failed is None:
                break
            screen.line(f"{failed[0]}\n{failed[1]}")
            # only the download can be done over; what comes after it can't
            if step != "rayefetch" or questions is None or not questions.yes("retry", True):
                screen.line(ask.say(lang, "failed"))
                screen.line(ask.say(lang, "log", LOG))
                return False
    return True


def main():
    options = argparse.ArgumentParser(prog="raye-setup-text")
    options.add_argument("--answers")
    options.add_argument("--check")
    given = options.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("raye-setup-text: run it as root")
    questions = None
    try:
        if given.check or given.answers:
            full, disk_answer = from_file(given.check or given.answers)
            if given.check:
                print(json.dumps({"disk": disk_answer, "steps": steps_for(full["system"])[0]}, indent=1))
                return 0
            if full.get("confirm") != "install":
                raise answers.Wrong("confirm", 'must be "install"')
        else:
            questions = ask.Questions()
            full, disk_answer = questions.everything(answers.started())
    except (answers.Wrong, OSError, ValueError) as no:
        print(f"raye-setup-text: {no}", file=sys.stderr)
        return 2
    except (ask.Stop, KeyboardInterrupt, EOFError):
        print("\n" + ask.say(questions.lang if questions else "en", "not-started"))
        return 3
    screen = Screen(LOG)
    try:
        done = install(full, disk_answer, screen, questions)
    except KeyboardInterrupt:
        done = False
    finally:
        subprocess.run([PRIVATE, "clear"])
    if not done:
        subprocess.run([PRIVATE, "release"])
        return 1
    if os.path.exists(CODE):
        with open(CODE, encoding="ascii") as f:
            screen.line(ask.say(full["lang"], "key-code", f.read().strip()))
    screen.line(ask.say(full["lang"], "done"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
