# SPDX-License-Identifier: GPL-3.0-or-later
"""The questions of the command line, one after the other."""
import getpass
import json
import pwd
import shutil
import subprocess
import zoneinfo

import answers
from words import say

DOWNLOAD = {"full": "2.2 GB", "system": "1 GB"}
GB = 1000 ** 3


class Stop(Exception):
    """The person stopped before anything was written."""


def named(disk):
    """A disk as Setup's own page names it; "where" is newer than 3.0."""
    where = {"usb-stick": "USB", "usb-disk": "USB", "card": "SD"}.get(disk.get("where"))
    parts = [disk.get("name") or disk.get("model") or "?", size(disk.get("size") or 0), where, f"({disk['node']})"]
    return "  ".join(part for part in parts if part)


class Questions:
    def __init__(self, ask=input, hidden=getpass.getpass, show=print):
        self.ask, self.hidden, self.show, self.lang = ask, hidden, show, "en"

    def say(self, key, *values):
        return say(self.lang, key, *values)

    def choose(self, title, options):
        """Position of the option picked."""
        self.show("\n" + title)
        for at, text in enumerate(options, 1):
            self.show(f"  {at}) {text}")
        while True:
            said = self.ask(self.say("pick") + ": ").strip()
            if said.isdigit() and 1 <= int(said) <= len(options):
                return int(said) - 1
            self.show(self.say("wrong"))

    def yes(self, key, otherwise=False):
        good, bad = self.say("yes"), self.say("no")
        shown = f"{good.upper()}/{bad}" if otherwise else f"{good}/{bad.upper()}"
        while True:
            said = self.ask(f"{self.say(key)} [{shown}]: ").strip().lower()
            if not said:
                return otherwise
            if said in (good, "y"):
                return True
            if said == bad:
                return False
            self.show(self.say("wrong"))

    def text(self, key, otherwise="", good=None, bad="wrong"):
        while True:
            shown = f"{self.say(key)} [{otherwise}]: " if otherwise else f"{self.say(key)}: "
            said = self.ask(shown).strip() or otherwise
            if good is None or good(said):
                return said
            self.show(self.say(bad, said))

    def secret(self, key, good=None):
        while True:
            first = self.hidden(self.say(key) + ": ")
            if good and not good(first):
                self.show(self.say("bad-answer", f"< {answers.SHORTEST_PASSWORD}"))
            elif first != self.hidden(self.say("twice") + ": "):
                self.show(self.say("differ"))
            else:
                return first

    # ---- the pages
    def disk(self, read=None):
        read = read or disk_report
        while True:
            report = read()
            usable = [d for d in report["disks"] if not d.get("blocked") and d["options"]]
            for d in report["disks"]:
                if d.get("blocked") and d["blocked"] != "live":
                    self.show(self.say("disk-blocked", named(d), d["blocked"]))
            if not usable:
                self.show(self.say("disk-none", "28 GB"))
            at = self.choose(self.say("disk"), [named(d) for d in usable] +
                             [self.say("parts"), self.say("again"), self.say("stop")])
            if at == len(usable) + 2:
                raise Stop
            if at == len(usable):
                shell("cfdisk")
            if at >= len(usable):
                continue
            disk = usable[at]
            options = disk["options"]
            at = self.choose(self.say("disk-how"), [self.option(o) for o in options] + [self.say("again")])
            if at == len(options):
                continue
            option, keep = options[at], None
            if option["mode"] == "shrink":
                keep = self.left(option)
            return disk, option, keep

    def left(self, option):
        low, high = -(-option["keepMin"] // GB), option["keepMax"] // GB
        if low > high:
            return option["keepDefault"]
        said = self.text("left", str(max(low, min(high, option["keepDefault"] // GB))),
                         lambda x: x.isdigit() and low <= int(x) <= high) if low == high else \
            self.text_between("left", low, high, option["keepDefault"] // GB)
        mib = 1024 ** 2
        return max(option["keepMin"], min(option["keepMax"], int(said) * GB // mib * mib))

    def text_between(self, key, low, high, first):
        first = max(low, min(high, first))
        while True:
            said = self.ask(f"{self.say(key, low, high)} [{first}]: ").strip() or str(first)
            if said.isdigit() and low <= int(said) <= high:
                return said
            self.show(self.say("wrong"))

    def option(self, option):
        name = f"{option.get('name') or '?'} ({option.get('node', '')}, {size(option.get('bytes') or 0)})"
        return {"erase": self.say("erase"), "free": self.say("free", size(option.get("bytes") or 0)),
                "shrink": self.say("shrink", f"{option.get('name') or '?'} ({option.get('node', '')})"),
                "replace": self.say("replace", name), "keep": self.say("keep", name)}[option["mode"]]

    def person(self):
        taken = {entry.pw_name for entry in pwd.getpwall()}
        name = self.text("fullname", "", lambda x: x.isprintable() and ":" not in x and "," not in x, "bad-answer")
        first = "".join(c for c in name.split(" ")[0].lower() if c.isascii() and c.isalnum()).lstrip("0123456789")
        user = self.text("username", first, lambda x: bool(answers.USER.fullmatch(x)) and x not in taken, "bad-answer")
        secret = self.secret("password", lambda x: len(x) >= answers.SHORTEST_PASSWORD)
        host = self.text("hostname", f"{user}-pc".replace("_", "-"), lambda x: bool(answers.HOST.fullmatch(x)), "bad-answer")
        return {"fullname": name, "username": user, "password": secret, "hostname": host}

    def everything(self, start):
        """start: language and keyboard, from the first screens."""
        self.lang = start["lang"]
        self.show("\n" + self.say("hello"))
        # what else the first screens left (Accessibility) is no answer of the install
        given = {key: start[key] for key in ("lang", "locale", "layout", "variant")}
        given["system"] = answers.SYSTEMS[self.choose(self.say("system"), [self.say("full"), self.say("bare")])]
        self.show("\n" + self.say("internet", DOWNLOAD[given["system"]]))
        zones = zoneinfo.available_timezones()
        given["zone"] = self.text("zone", "", lambda x: x in zones and bool(answers.ZONE.fullmatch(x)), "no-zone")
        disk, option, keep = self.disk()
        given["passphrase"] = self.secret("secret", bool) if self.yes("encrypt") else ""
        given |= self.person()
        given["privacy"] = {"location": self.yes("location", True), "history": self.yes("history", True),
                            "diagnostics": self.yes("diagnostics")}
        full = answers.check(given)
        self.confirm(disk, option)
        return full, answers.for_disk_step(disk, option, full["passphrase"], keep)

    def confirm(self, disk, option):
        self.show(f"\n{self.say('summary')}: {disk.get('model') or '?'} ({disk['node']}), {self.option(option)}")
        if option["mode"] == "erase":
            self.show(self.say("warn-erase", f"{disk.get('model') or '?'}, {size(disk['size'])}, {disk['node']}"))
        elif option["mode"] == "replace":
            self.show(self.say("warn-replace", option["node"]))
        word = self.say("go-word")
        if self.ask(self.say("go", word) + ": ").strip().lower() != word:
            raise Stop


def size(count):
    return f"{count / GB:.0f} GB" if count < 1000 * GB else f"{count / GB / 1000:.1f} TB"


def disk_report():
    done = subprocess.run(["/usr/libexec/raye-disks"], capture_output=True, text=True, timeout=300)
    return json.loads(done.stdout)


def shell(*argv):
    argv = list(argv) if argv and shutil.which(argv[0]) else ["/bin/bash", "-l"]
    subprocess.run(argv)
