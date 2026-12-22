#!/usr/bin/python3 -I
# SPDX-License-Identifier: GPL-3.0-or-later
"""The first screens of the net install, the only ones in the ISO: language,
keyboard, Wi-Fi or cable. Then the newest signed raye-netinstall is installed
in the live system's memory, and that package does all the rest. Keep this
small: what is here can only change with a new ISO."""
import os
import pathlib
import subprocess
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import wifi  # noqa: E402
from words import ACCESSIBILITY, LANGUAGES, say  # noqa: E402

CHOICES = "/run/raye-setup/choices"
LAYOUTS = "/usr/share/X11/xkb/rules/base.lst"
PACKAGE = "raye-netinstall"
NEXT = "/usr/libexec/raye-netinstall"
LOG = "/var/log/raye-net-start.log"
SOURCES = "/usr/share/raye/net-start/sources"
MIRRORS = "/etc/apt/mirrors/raye.list"
TITLE = "Raye Linux Net Install"
BACK_TO_NETWORK = 10
LARGE = "/usr/share/consolefonts/Uni2-TerminusBold32x16.psf.gz"
NEEDS = ("large", "reader", "osk")
APT = ("apt-get", "-q", "-y", "-o", f"Dir::Etc::sourceparts={SOURCES}", "-o", "Acquire::Retries=3",
       "-o", "Acquire::http::Timeout=20", "-o", "Acquire::https::Timeout=20", "-o", "APT::Install-Recommends=false",
       "-o", "APT::Update::Error-Mode=any")


def layouts(path=LAYOUTS):
    """({layout: name}, {layout: {variant: name}}) from xkb's own list."""
    names, variants, part = {}, {}, ""
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("!"):
                part = line[1:].strip()
            elif part == "layout" and line.strip() and line.split()[0] != "custom":
                layout, name = line.split(None, 1)
                names[layout] = name.strip()
            elif part == "variant" and ":" in line:
                left, name = line.split(":", 1)
                variant, layout = left.split()
                variants.setdefault(layout, {})[variant] = name.strip()
    return names, variants


def room(lines, columns):
    """The size of a box: as asked, or what large text leaves on this screen."""
    try:
        size = os.get_terminal_size(sys.stdin.fileno())
    except (OSError, ValueError):
        return lines, columns
    return min(lines, max(size.lines - 1, 8)), min(columns, max(size.columns - 2, 30))


class Screen:
    """whiptail's boxes."""

    def __init__(self, lang="en", run=subprocess.run):
        self.lang, self.run = lang, run

    def say(self, key, value=""):
        return say(self.lang, key, value)

    def box(self, *argv, back=True):
        """What was answered, None for Back."""
        buttons = ["--ok-button", self.say("ok"), "--cancel-button", self.say("back")]
        done = self.run(["whiptail", "--title", TITLE, *buttons, *([] if back else ["--nocancel"]), *argv],
                        stderr=subprocess.PIPE, text=True)
        return done.stderr if done.returncode == 0 else None

    def menu(self, text, rows, back=True):
        """Position of the row picked, None for Back."""
        shown = [cell for at, row in enumerate(rows) for cell in (str(at), row)]
        lines, columns = room(22, 76)
        said = self.box("--notags", "--menu", "--", text, str(lines), str(columns), str(max(lines - 9, 1)), *shown, back=back)
        return int(said) if said is not None and said.isdigit() else None

    def ticks(self, text, rows, on):
        """Positions of the rows left ticked, None for Back."""
        shown = [cell for at, row in enumerate(rows) for cell in (str(at), row, "ON" if on[at] else "OFF")]
        lines, columns = room(14, 76)
        said = self.box("--notags", "--separate-output", "--checklist", "--", text, str(lines), str(columns),
                        str(len(rows)), *shown)
        return None if said is None else [int(at) for at in said.split()]

    def ask(self, text, hidden=False):
        return self.box("--passwordbox" if hidden else "--inputbox", "--", text, *map(str, room(12, 70)))

    def tell(self, text):
        self.box("--msgbox", "--", text, *map(str, room(12, 70)))

    def wait(self, text):
        self.run(["whiptail", "--title", TITLE, "--infobox", "--", text, *map(str, room(8, 70))], env={**os.environ, "TERM": "linux"})


def language(screen):
    """(language, locale, keyboards, asked for accessibility)"""
    asked = False
    while True:
        at = screen.menu("Language / Langue / Sprache / Idioma / Lingua / Мова",
                         [name for name, *_ in LANGUAGES] + ([] if asked else [ACCESSIBILITY]), back=False) or 0
        if at < len(LANGUAGES):
            return (*LANGUAGES[at][1:], asked)
        # readable at once, the rest is asked in the person's language
        asked = True
        text_size(True)


def text_size(large):
    subprocess.run(["setfont", LARGE] if large else ["setupcon", "--force", "-f"], capture_output=True)


def accessibility(screen):
    """What the person needs, None for Back. Raye Setup's package reads it."""
    said = screen.ticks(screen.say("access"), [screen.say(key) for key in NEEDS], (True, False, False))
    if said is None:
        return None
    if 0 not in said:
        text_size(False)
    return [NEEDS[at] for at in said]


def keyboard(screen, first):
    """(layout, variant), None for Back."""
    names, variants = layouts()

    def named(key):
        layout, _, variant = key.partition(":")
        return variants.get(layout, {}).get(variant) or names.get(layout, layout)
    while True:
        at = screen.menu(screen.say("keyboard"), [named(key) for key in first] + [screen.say("other")])
        if at is None:
            return None
        if at < len(first):
            layout, _, variant = first[at].partition(":")
            return layout, variant
        every = sorted(names, key=names.get)
        at = screen.menu(screen.say("keyboard"), [names[key] for key in every])
        if at is None:
            continue
        own = sorted(variants.get(every[at], {}).items(), key=lambda pair: pair[1])
        kind = screen.menu(names[every[at]], [screen.say("plain")] + [name for _, name in own])
        if kind is not None:
            return every[at], own[kind - 1][0] if kind else ""


def use_keyboard(layout, variant):
    with open("/etc/default/keyboard", "w", encoding="ascii") as f:
        f.write(f'XKBMODEL="pc105"\nXKBLAYOUT="{layout}"\nXKBVARIANT="{variant}"\nXKBOPTIONS=""\nBACKSPACE="guess"\n')
    subprocess.run(["setupcon", "--force", "-k"], capture_output=True)


def online(wait=12):
    """NetworkManager's own check; a cable just plugged in needs a moment."""
    until = time.monotonic() + wait
    while wifi.nmcli("networking", "connectivity", "check")[1].strip() != "full":
        if time.monotonic() >= until:
            return False
        time.sleep(1)
    return True


def network(screen, force=False):
    """True once the Internet answers, False for Back."""
    screen.wait(screen.say("looking"))
    while force or not online():
        force = False
        shown = wifi.scan()[:40]
        own = ["cable", "hidden", "again"]
        rows = [f"{name}  {strength} %" for name, strength, _ in shown] + [screen.say(key) for key in own]
        at = screen.menu(screen.say("net"), rows)
        if at is None:
            return False
        if at < len(shown):
            join(screen, shown[at][0], shown[at][2])
        elif own[at - len(shown)] == "hidden":
            hidden(screen)
        screen.wait(screen.say("looking"))
    return True


def hidden(screen):
    name = screen.ask(screen.say("name"))
    if not name or len(name.encode()) > 32 or not name.isprintable():
        return
    kinds = (wifi.PERSONAL, wifi.WPA3, wifi.ENTERPRISE, wifi.OPEN)
    at = screen.menu(screen.say("protection"), [screen.say(kind) for kind in kinds])
    if at is not None:
        join(screen, name, kinds[at], True)


def join(screen, name, how, hide=False):
    if how is None:
        screen.tell(screen.say("old", name))
        return
    more = {}
    if how == wifi.ENTERPRISE:
        at = screen.menu(screen.say("method"), ["PEAP", "TTLS"])
        more["user"] = screen.ask(screen.say("user") + "\n\n" + screen.say("unchecked")) if at is not None else ""
        if not more["user"]:
            return
        more["method"] = ("peap", "ttls")[at]
    if how != wifi.OPEN:
        more["key"] = screen.ask(screen.say("password", name), hidden=True)
        if more["key"] is None:
            return
        if not wifi.good_key(more["key"], how):
            screen.tell(screen.say("refused", name))
            return
    screen.wait(screen.say("joining", name))
    if not wifi.join(name, how, hidden=hide, **more):
        screen.tell(screen.say("refused", name))


def servers():
    with open(MIRRORS, encoding="utf-8") as f:
        return [line.split()[0] for line in f if line.strip() and not line.startswith("#")]


def next_first():
    """The first server goes to the end of the list: apt asks the others by
    itself when one is silent, but not when one sends a wrong signature."""
    urls = servers()
    with open(MIRRORS, "w", encoding="utf-8") as f:
        f.writelines(f"{url}\tpriority:{at}\n" for at, url in enumerate(urls[1:] + urls[:1], 1))


def get(screen, run=subprocess.run):
    """None once the package is in, else the word for what went wrong."""
    screen.wait(screen.say("getting"))
    said = None
    for _ in servers():
        now = fetch(run)
        if now is None:
            return None
        # a wrong file says more than a server that is away
        said = "changed" if "changed" in (now, said) else now
        next_first()
    return said


def fetch(run):
    """apt installs nothing that the signed list doesn't vouch for."""
    with open(LOG, "a+", encoding="utf-8", errors="replace") as log:
        start = log.seek(0, os.SEEK_END)
        for argv in ([*APT, "update"], [*APT, "install", PACKAGE]):
            if run(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT).returncode:
                log.seek(start)
                said = log.read()
                wrong = ("Hash Sum mismatch", "unexpected size", "is not signed", "NO_PUBKEY", "BADSIG", "EXPKEYSIG",
                         "signature", "cannot be authenticated")
                return "changed" if any(word in said for word in wrong) else "failed"
    return None


def leave(lang, locale, layout, variant, needs=()):
    os.makedirs(os.path.dirname(CHOICES), exist_ok=True)
    with open(CHOICES, "w", encoding="utf-8") as f:
        f.write(f"lang={lang}\nlocale={locale}\nlayout={layout}\nvariant={variant}\naccess={','.join(needs)}\n")


def main():
    way = sys.argv[1] if len(sys.argv) > 1 else "window"
    screen = Screen()
    while True:
        screen.lang, locale, first, asked = language(screen)
        needs = accessibility(screen) if asked else ()
        if needs is None:
            text_size(False)
            continue
        keys = keyboard(screen, first)
        if keys is None:
            continue
        use_keyboard(*keys)
        leave(screen.lang, locale, *keys, needs)
        if network(screen):
            break
    while True:
        said = get(screen)
        if said is None:
            code = subprocess.run([NEXT, way]).returncode
            if code == 0:
                return 0
            said = "stopped"
        if said == "stopped" and code == BACK_TO_NETWORK:
            network(screen, force=True)
            continue
        at = screen.menu(screen.say(said), [screen.say(key) for key in ("retry", "change", "shell", "restart")], back=False)
        if at == 1:
            network(screen, force=True)
        elif at == 2:
            subprocess.run(["/bin/bash", "-l"], cwd="/root")
        elif at == 3:
            subprocess.run(["systemctl", "reboot"])
            time.sleep(60)


if __name__ == "__main__":
    sys.exit(main())
