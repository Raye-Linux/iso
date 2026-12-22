# SPDX-License-Identifier: GPL-3.0-or-later
"""One record of everything asked, whoever filled it in: a person at the
prompts or a file. Checked in one place, then handed to the install steps in
the files Raye Setup's own pages write."""
import json
import os
import re

ANSWERS = "/run/raye-setup"
PRIVATE = "/run/raye-setup-root"
SYSTEMS = ("full", "system")
MODES = ("erase", "shrink", "free", "replace", "keep")
USER = re.compile(r"[a-z_][a-z0-9_-]{0,30}")
HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
XKB = re.compile(r"[A-Za-z0-9_-]{1,64}")
LOCALE = re.compile(r"[a-z]{2,3}_[A-Z]{2}\.UTF-8")
ZONE = re.compile(r"[A-Za-z_]+(?:/[A-Za-z0-9_+-]+){1,2}")
HASH = re.compile(r"\$(?:y|6|2b)\$[^\s:]{20,200}")
SHORTEST_PASSWORD = 6
KNOWN = {"lang", "locale", "layout", "variant", "zone", "hostname", "fullname", "username", "password",
         "password_hash", "passphrase", "system", "disk", "privacy", "confirm"}


class Wrong(Exception):
    """key: which answer; the word says what is wrong with it."""

    def __init__(self, key, reason):
        super().__init__(f"{key}: {reason}")
        self.key, self.reason = key, reason


def started(path=os.path.join(ANSWERS, "choices")):
    """Language and keyboard, as the first screens left them."""
    with open(path, encoding="utf-8") as f:
        said = dict(line.rstrip("\n").partition("=")[::2] for line in f)
    return {key: said.get(key, "") for key in ("lang", "locale", "layout", "variant", "access")}


def one_line(text):
    return isinstance(text, str) and text.isprintable()


def check(given, forbidden=()):
    """The same record, complete, or Wrong. Nothing is guessed about the disk."""
    if not isinstance(given, dict):
        raise Wrong("file", "not a list of answers")
    extra = sorted(set(given) - KNOWN)
    if extra:
        raise Wrong(extra[0], "unknown answer")
    full = {"lang": "en", "locale": "en_US.UTF-8", "layout": "us", "variant": "", "fullname": "", "system": "full",
            "password": "", "password_hash": "", "passphrase": "",
            "privacy": {"location": True, "diagnostics": False, "history": True}, **given}
    for key, rule in (("locale", LOCALE), ("layout", XKB), ("zone", ZONE), ("hostname", HOST), ("username", USER)):
        if not isinstance(full.get(key), str) or not rule.fullmatch(full[key]):
            raise Wrong(key, "missing or not valid")
    if full["variant"] and not XKB.fullmatch(full["variant"]):
        raise Wrong("variant", "not valid")
    if full["username"] in forbidden:
        raise Wrong("username", "used by the system")
    if not one_line(full["fullname"]) or ":" in full["fullname"] or "," in full["fullname"]:
        raise Wrong("fullname", "not valid")
    if bool(full["password"]) == bool(full["password_hash"]):
        raise Wrong("password", "give either password or password_hash")
    if full["password_hash"] and not HASH.fullmatch(full["password_hash"]):
        raise Wrong("password_hash", "not a yescrypt, SHA-512 or bcrypt hash")
    if full["password"] and (not one_line(full["password"]) or len(full["password"]) < SHORTEST_PASSWORD):
        raise Wrong("password", f"at least {SHORTEST_PASSWORD} characters")
    if full["passphrase"] and not one_line(full["passphrase"]):
        raise Wrong("passphrase", "not valid")
    if full["system"] not in SYSTEMS:
        raise Wrong("system", "full or system")
    return full


def pick(report, wanted):
    """(disk, option) of the live report that match, or Wrong. An answer file
    names what it means; the first disk found is never taken for it."""
    if not isinstance(wanted, dict) or wanted.get("mode") not in MODES:
        raise Wrong("disk", "say which disk, and erase, shrink, free, replace or keep")
    names = [key for key in ("node", "id") if wanted.get(key)]
    if not names:
        raise Wrong("disk", "give node or id")
    disks = [d for d in report["disks"] if all(d.get(key) == wanted[key] for key in names)]
    if len(disks) != 1:
        raise Wrong("disk", "no such disk" if not disks else "more than one disk fits")
    disk = disks[0]
    if disk.get("blocked"):
        raise Wrong("disk", "can't be used: " + disk["blocked"])
    options = [o for o in disk["options"] if o["mode"] == wanted["mode"]
               and ("partition" not in wanted or o.get("node") == wanted["partition"])
               and ("start" not in wanted or o.get("start") == wanted["start"])]
    if len(options) != 1:
        raise Wrong("disk", f"{wanted['mode']} is not possible here" if not options else "say which partition")
    return disk, options[0]


def for_disk_step(disk, option, encrypt, keep=None):
    """answer-disk, as the disk page writes it (DiskLogic.js, answer)."""
    mode = option["mode"]
    said = {"mode": mode, "disk": disk["node"], "id": disk.get("id"), "encrypt": bool(encrypt),
            "install": {"erase": "erase", "replace": "replace", "keep": "replace"}.get(mode, "alongside"),
            "diskLabel": disk.get("model") or disk["node"], "details": ""}
    if mode == "shrink":
        left = option["keepDefault"] if keep is None else keep
        if not option["keepMin"] <= left <= option["keepMax"]:
            raise Wrong("disk", "that size is not possible")
        said["keep"] = left
    if mode in ("shrink", "replace", "keep"):
        said["partition"] = option["node"]
    if mode == "free":
        said["start"] = option["start"]
    return said


def shared_values(full):
    """What Raye Setup's pages leave in GlobalStorage."""
    region, _, zone = full["zone"].partition("/")
    names = ("LANG", "LC_ADDRESS", "LC_IDENTIFICATION", "LC_MEASUREMENT", "LC_MONETARY", "LC_NAME", "LC_NUMERIC",
             "LC_PAPER", "LC_TELEPHONE", "LC_TIME")
    # the "packages" step makes package names of it: language-pack-fr
    return {"locale": full["locale"].split("_")[0], "localeConf": {name: full["locale"] for name in names},
            "locationRegion": region, "locationZone": zone, "keyboardLayout": full["layout"],
            "keyboardVariant": full["variant"], "username": full["username"], "fullname": full["fullname"],
            "hostname": full["hostname"], "password": full["password"] or full["password_hash"],
            "passwordIsHash": bool(full["password_hash"]), "hasInternet": True,
            "branding": {"bootloaderEntryName": "Raye Linux"}}


def _put(folder, name, text, mode):
    path = os.path.join(folder, name)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        os.fchmod(f.fileno(), mode)
        f.write(text)


def leave(full, disk_answer, shown=ANSWERS, private=PRIVATE):
    """The files the steps read. The disk password only in root's own folder."""
    os.makedirs(shown, exist_ok=True)
    _put(shown, "choices", "".join(f"{key}={full[key]}\n" for key in ("lang", "locale", "layout", "variant")), 0o644)
    _put(shown, "answer-system", f"system={full['system']}\n", 0o644)
    _put(shown, "answer-disk", json.dumps(disk_answer), 0o644)
    _put(shown, "answer-privacy", " ".join(f"{k}={int(bool(v))}" for k, v in full["privacy"].items()), 0o644)
    _put(private, "answer-disk-passphrase", full["passphrase"], 0o600)
