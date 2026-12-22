# SPDX-License-Identifier: GPL-3.0-or-later
"""The steps that are C++ inside Calamares, for the command line.

Each one leaves what the C++ one leaves on a Raye system; tests/test_textsetup.py
holds the list. A step returns None, or (title, text) when it failed."""
import os
import re
import shlex
import subprocess

SUDOERS = "etc/sudoers.d/10-installer"


def _write(root, name, text, mode=0o644):
    path = os.path.join(root, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, mode)


def machineid(lib, conf):
    root = lib.globalstorage.value("rootMountPoint")
    path = os.path.join(root, "etc/machine-id")
    if os.path.lexists(path):
        os.unlink(path)
    if subprocess.run(["systemd-machine-id-setup", "--root=" + root], capture_output=True).returncode:
        return ("The new system has no identity", "systemd-machine-id-setup failed")
    dbus = os.path.join(root, "var/lib/dbus/machine-id")
    os.makedirs(os.path.dirname(dbus), exist_ok=True)
    if os.path.lexists(dbus):
        os.unlink(dbus)
    os.symlink("/etc/machine-id", dbus)
    return None


def locale(lib, conf):
    gs = lib.globalstorage
    root, zone = gs.value("rootMountPoint"), f"{gs.value('locationRegion')}/{gs.value('locationZone')}"
    if not os.path.exists(os.path.join(root, "usr/share/zoneinfo", zone)):
        return ("The time zone couldn't be set", zone)
    link = os.path.join(root, "etc/localtime")
    if os.path.lexists(link):
        os.unlink(link)
    os.symlink("/usr/share/zoneinfo/" + zone, link)
    _write(root, "etc/timezone", zone + "\n")
    return None


def keyboard(lib, conf):
    """/etc/default/keyboard is rayesetupchoices' work; this is the rest."""
    gs = lib.globalstorage
    root, layout, variant = gs.value("rootMountPoint"), gs.value("keyboardLayout"), gs.value("keyboardVariant") or ""
    option = f'        Option "XkbVariant" "{variant}"\n' if variant else ""
    _write(root, "etc/X11/xorg.conf.d/00-keyboard.conf",
           'Section "InputClass"\n        Identifier "system-keyboard"\n        MatchIsKeyboard "on"\n'
           f'        Option "XkbLayout" "{layout}"\n        Option "XkbModel" "pc105"\n{option}EndSection\n')
    return None


def users(lib, conf):
    gs, call = lib.globalstorage, lib.utils.target_env_call
    root, name = gs.value("rootMountPoint"), gs.value("username")
    group = conf.get("sudoersGroup")
    if group:
        _write(root, SUDOERS, f"%{group} ALL=(ALL) ALL\n", 0o440)
    for wanted in conf.get("defaultGroups") or []:
        if call(["getent", "group", wanted]) and call(["groupadd", "--system", wanted]):
            return ("The account couldn't be made", f"group {wanted}")
    argv = ["useradd", "-m", "-U", "-s", (conf.get("user") or {}).get("shell", "/bin/bash"),
            "-c", gs.value("fullname") or "", "-G", ",".join(conf.get("defaultGroups") or []), name]
    if gs.value("reuseHome") or os.path.isdir(os.path.join(root, "home", name)):
        argv.insert(1, "-M")
        argv.remove("-m")
    if call(argv):
        return ("The account couldn't be made", f"useradd {name}")
    password = gs.value("password")
    argv = ["chpasswd", "-e"] if gs.value("passwordIsHash") else ["chpasswd"]
    gs.remove("password")
    if call(argv, f"{name}:{password}\n"):
        return ("The password couldn't be set", name)
    call(["passwd", "-dl", "root"])
    host = gs.value("hostname")
    _write(root, "etc/hostname", host + "\n")
    _write(root, "etc/hosts", "# Host addresses\n127.0.0.1  localhost\n127.0.1.1  " + host +
           "\n::1        localhost ip6-localhost ip6-loopback\nff02::1    ip6-allnodes\nff02::2    ip6-allrouters\n")
    return None


def luksbootkeyfile(lib, conf):
    """Only a system whose /boot is itself encrypted needs a key file, and
    Raye's never is: anything else is a disk step gone wrong."""
    parts = lib.globalstorage.value("partitions") or []
    locked = [p for p in parts if p.get("mountPoint") == "/" and p.get("luksMapperName")]
    if locked and not any(p.get("mountPoint") == "/boot" and not p.get("luksMapperName") for p in parts):
        return ("The encrypted disk couldn't be set up", "there is no separate /boot")
    return None


def initramfs(lib, conf):
    if lib.utils.target_env_call(["update-initramfs", "-k", "all", "-c"]):
        return ("The start file couldn't be made", "update-initramfs failed")
    return None


def shellprocess(lib, conf):
    root, outside = lib.globalstorage.value("rootMountPoint"), conf.get("dontChroot", False)
    script = conf.get("script") or []
    for entry in [script] if isinstance(script, (str, dict)) else script:
        line = entry["command"] if isinstance(entry, dict) else entry
        limit = entry.get("timeout", conf.get("timeout", 30)) if isinstance(entry, dict) else conf.get("timeout", 30)
        may_fail, line = line.startswith("-"), line.removeprefix("-")
        line = line.replace("${ROOT}", shlex.quote(root) if outside else "")
        line = line.replace("${USER}", shlex.quote(lib.globalstorage.value("username") or ""))
        argv = ["/bin/sh", "-c", line]
        try:
            code = lib.utils.host_env_process_output(argv, None, "", limit) if outside else \
                lib.utils.target_env_call(argv, "", limit)
        except subprocess.CalledProcessError as failed:
            code = failed.returncode
        if code and not may_fail:
            return ("A step of the install failed", f"{line} ({code})")
    return None


def umount(lib, conf):
    root = lib.globalstorage.value("rootMountPoint")
    if not root:
        return None
    subprocess.run(["swapoff", os.path.join(root, "swap/swapfile")], capture_output=True)
    subprocess.run(["sync", "-f", root], capture_output=True)
    done = subprocess.run(["umount", "-R", root], capture_output=True, text=True)
    if done.returncode:
        return ("The new disk couldn't be released", done.stderr.strip())
    shown = subprocess.run(["dmsetup", "ls", "--target", "crypt"], capture_output=True, text=True).stdout
    for name in re.findall(r"^(luks-[0-9a-f-]+)\s", shown, re.M):
        subprocess.run(["cryptsetup", "close", name], capture_output=True)
    return None


STEPS = {"machineid": machineid, "localeq": locale, "keyboardq": keyboard, "usersq": users,
         "luksbootkeyfile": luksbootkeyfile, "initramfs": initramfs, "shellprocess": shellprocess, "umount": umount}
