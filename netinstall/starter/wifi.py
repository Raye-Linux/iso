# SPDX-License-Identifier: GPL-3.0-or-later
"""Wi-Fi for the command line. Each network becomes a NetworkManager file only
root reads: a password is never on a command line, and the networkcfg step
takes the file to the new system."""
import os
import re
import subprocess
import uuid

FOLDER = "/etc/NetworkManager/system-connections"
OPEN, PERSONAL, WPA3, ENTERPRISE = "open", "personal", "wpa3", "enterprise"
# what the login to a company's or school's network is wrapped in
METHODS = {"peap": "mschapv2", "ttls": "pap"}
KEY_HEX = re.compile(r"[0-9A-Fa-f]{64}")


def kind(security):
    """How a network of `nmcli -f SECURITY` is joined, None when it can't be."""
    said = security.split()
    if "802.1X" in said:
        return ENTERPRISE
    if "WPA1" in said or "WPA2" in said:
        return PERSONAL     # NetworkManager uses WPA3 by itself where both are on
    if "WPA3" in said:
        return WPA3
    if "WEP" in said:
        return None
    return OPEN


def networks(text):
    """[(name, strength, kind)] from nmcli -t, the strongest of each name."""
    found = {}
    for line in text.splitlines():
        # -t writes ":" inside a value as "\:"
        cells = line.replace("\\\\", "\0").replace("\\:", "\1").split(":")
        if len(cells) < 3:
            continue
        name = cells[0].replace("\1", ":").replace("\0", "\\")
        if name and name.isprintable() and cells[1].isdigit():
            if name not in found or found[name][0] < int(cells[1]):
                found[name] = (int(cells[1]), kind(cells[2]))
    return sorted(((n, s, k) for n, (s, k) in found.items()), key=lambda x: -x[1])


def good_key(key, how):
    if not key or not key.isprintable():
        return False
    if how != PERSONAL:
        return True
    return 8 <= len(key.encode()) <= 63 or bool(KEY_HEX.fullmatch(key))


def written(value):
    """A value as GLib's key files write it."""
    value = value.replace("\\", "\\\\").replace("\t", "\\t")
    return "\\s" + value[1:] if value.startswith(" ") else value


def profile(name, how, key="", user="", method="peap", hidden=False, number=""):
    """The text of a NetworkManager connection file."""
    number = number or str(uuid.uuid4())
    # a list of bytes needs no care with ";" or names that aren't UTF-8
    lines = ["[connection]", f"id={written(name)}", f"uuid={number}", "type=wifi", "",
             "[wifi]", "mode=infrastructure", "ssid=" + "".join(f"{byte};" for byte in name.encode())]
    if hidden:
        lines.append("hidden=true")
    if how in (PERSONAL, WPA3):
        lines += ["", "[wifi-security]", "key-mgmt=" + ("sae" if how == WPA3 else "wpa-psk"), f"psk={written(key)}"]
    elif how == ENTERPRISE:
        lines += ["", "[wifi-security]", "key-mgmt=wpa-eap", "", "[802-1x]", f"eap={method};",
                  f"identity={written(user)}", f"password={written(key)}", f"phase2-auth={METHODS[method]}"]
    return "\n".join([*lines, "", "[ipv4]", "method=auto", "", "[ipv6]", "method=auto", ""]), number


def nmcli(*argv, limit=60):
    try:
        done = subprocess.run(["nmcli", *argv], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              errors="replace", timeout=limit, env={**os.environ, "LC_ALL": "C.UTF-8"})
    except subprocess.TimeoutExpired:
        return 1, ""
    return done.returncode, done.stdout


def scan():
    return networks(nmcli("-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list", "--rescan", "yes")[1])


def has_card():
    return any(line == "wifi" for line in nmcli("-t", "-f", "TYPE", "device")[1].splitlines())


def join(name, how, folder=FOLDER, run=nmcli, **more):
    """True once connected. A network that refuses leaves no file behind."""
    text, number = profile(name, how, **more)
    path = os.path.join(folder, f"raye-{number}.nmconnection")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    loaded, _ = run("connection", "load", path)
    if loaded == 0 and run("--wait", "45", "connection", "up", "uuid", number)[0] == 0:
        return True
    os.unlink(path)
    run("connection", "reload")
    return False
