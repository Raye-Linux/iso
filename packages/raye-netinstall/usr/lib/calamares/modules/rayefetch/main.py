#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
#
# The net install's system: downloads the packages and installs them on the
# new disk, where the normal ISO copies its image (rayecopy). Same packages,
# same order as iso/build.sh, so both end in the same system.
#
# Everything is downloaded before anything of the desktop is installed: a line
# that drops is waited for, and what is already there is not fetched again.
# apt checks every file against the signed index; no option here turns that off.
#
# /usr/share/raye/netinstall (built with the ISO):
#   full.list, system.list   what each choice installs
#   live-only.list           never on the new system, checked at the end
#   kernel.list              names of the newest Raye kernel, kept as files
#   locales                  the languages built in, as in the normal image
#   apt/                     sources, keys and pins, unpacked from the newest
#                            raye-release and its neighbours (raye-netinstall)

import os
import shutil
import signal
import subprocess
import sys
import threading
import time

import libcalamares

# Calamares runs this file without its folder on the import path.
sys.path.insert(0, libcalamares.job.working_path)
sys.dont_write_bytecode = True

import disk
import lent
import mirrors
import rayefetch_core as core
import ready

HERE = "/usr/share/raye/netinstall"
CHOICES = "/run/raye-setup/choices"
SYSTEM = "/run/raye-setup/answer-system"
SUITE = "resolute"
BASE = ("ca-certificates", "ubuntu-keyring", "systemd-sysv", "apt-utils", "gnupg", "tzdata", "curl")
# seconds without one new byte before the install stops and says why
PATIENCE = 900
KEPT_LINES = 400
# the installed system, its packages while they are downloaded, and what the
# steps after this one write
NEEDS = {"full": 13 * 1000 ** 3, "system": 7 * 1000 ** 3}
DONE = "var/lib/raye-netinstall"
# apt reads its sources from there while this step runs: Raye's list as
# measured here, without touching the file that raye-release owns
SOURCES = DONE + "/sources"
RAYE = DONE + "/raye.list"
# the packages' own scripts find this locale-gen first, and it does nothing:
# Setup's language step builds all of them once, after this one
QUIET = DONE + "/bin"
PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
# every server of Raye's packages, one a line, kept by raye-archive-keyring
LIST = "/etc/apt/mirrors/raye.list"
UBUNTU = ("etc/apt/mirrors/ubuntu-nearby.list", "etc/apt/mirrors/ubuntu-security-nearby.list")
RANK = "/usr/libexec/raye-ubuntu-mirrors"
SPEEDS = "var/lib/raye-system/ubuntu-speed"
WATCH = 5
EFI = "/sys/firmware/efi"
UPDATE_DONE = "/usr/lib/systemd/systemd-update-done"
NO_START = "usr/sbin/policy-rc.d"
APT = ("apt-get", "-q", "-y", "-o", "APT::Install-Recommends=false", "-o", "Acquire::Languages=none",
       "-o", "Acquire::Retries=3", "-o", "Acquire::http::Timeout=20", "-o", "Acquire::https::Timeout=20",
       "-o", "Dir::Etc::sourceparts=/" + SOURCES, "-o", "Dpkg::Options::=--force-confold")

TEXT = {
    "en": {"name": "Downloading and installing Raye",
           "title": "Raye couldn't be installed",
           core.NET: "The internet connection stopped, and nothing came for 15 minutes. Check it, then try again.",
           core.MISSING: "A file is missing on the servers: %1. This isn't your PC's fault. Try again later.",
           core.CHANGED: "A downloaded file isn't what the servers announced: %1. Try again in a few minutes.",
           core.SIGNATURE: "The packages' signature couldn't be checked, so nothing was installed from them. "
                           "Check that the PC's date and time are right.",
           core.FULL: "There isn't enough room on the disk: Raye needs %2, and %3 is free.",
           core.DISK: "The disk stopped accepting data.",
           core.STICK: "The USB stick couldn't be read.",
           core.BROKEN: "The packages on the servers don't fit together right now. Try again later.",
           core.PROGRAM: "This Raye Setup isn't complete, so the PC might not start afterwards. Nothing more was done. "
                         "Try again later.",
           core.START: "Raye was copied, but this PC wouldn't start with it yet. Don't restart: try again, or ask for help "
                       "with the lines below.",
           core.UNKNOWN: "The installation of the packages stopped."},
    "fr": {"name": "Téléchargement et installation de Raye",
           "title": "Raye n'a pas pu être installé",
           core.NET: "La connexion Internet s'est arrêtée et rien n'est arrivé pendant 15 minutes. Vérifiez-la, puis réessayez.",
           core.MISSING: "Un fichier manque sur les serveurs\u00a0: %1. Votre PC n'y est pour rien. Réessayez plus tard.",
           core.CHANGED: "Un fichier téléchargé n'est pas celui que les serveurs annoncent\u00a0: %1. Réessayez dans quelques minutes.",
           core.SIGNATURE: "La signature des paquets n'a pas pu être vérifiée\u00a0: rien n'a été installé. "
                           "Vérifiez la date et l'heure du PC.",
           core.FULL: "Il n'y a pas assez de place sur le disque\u00a0: Raye a besoin de %2, et %3 sont libres.",
           core.DISK: "Le disque a cessé d'accepter des données.",
           core.STICK: "La clé USB n'a pas pu être lue.",
           core.BROKEN: "Les paquets des serveurs ne vont pas ensemble en ce moment. Réessayez plus tard.",
           core.PROGRAM: "Ce Raye Setup n'est pas complet\u00a0: le PC pourrait ne pas démarrer ensuite. L'installation "
                         "s'arrête ici. Réessayez plus tard.",
           core.START: "Raye a été copié, mais ce PC ne démarrerait pas encore avec. Ne redémarrez pas\u00a0: réessayez, "
                       "ou demandez de l'aide avec les lignes ci-dessous.",
           core.UNKNOWN: "L'installation des paquets s'est arrêtée."},
}


class Stopped(Exception):
    def __init__(self, code, lines):
        super().__init__(code)
        self.code, self.lines = code, lines


def chosen(path, key, allowed, otherwise):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f.read(64 * 1024).splitlines():
                name, _, value = line.partition("=")
                if name.strip() == key and value.strip().strip("\"'") in allowed:
                    return value.strip().strip("\"'")
    except OSError:
        pass
    return otherwise


def pretty_name():
    return TEXT[chosen(CHOICES, "lang", TEXT, "en")]["name"]


def note(text):
    libcalamares.utils.debug("rayefetch: " + text)


def listen(argv, span=None, crawls=None):
    """(exit code, the last lines). Moves the bar with apt's own status, and
    ends a download that crawls: another server may do better."""
    status = None
    fds = ()
    if span:
        read, write = os.pipe()
        fds = (write,)
        argv = [*argv, "-o", f"APT::Status-Fd={write}"]

        def watch():
            with os.fdopen(read, encoding="utf-8", errors="replace") as f:
                for line in f:
                    share = core.progress(line, span)
                    if share is not None:
                        libcalamares.job.setprogress(share)
        status = threading.Thread(target=watch)
        status.start()
    note(" ".join(argv))
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, errors="replace", pass_fds=fds,
                               env={"PATH": PATH, "HOME": "/root", "LC_ALL": "C.UTF-8",
                                    "DEBIAN_FRONTEND": "noninteractive"})
    for fd in fds:
        os.close(fd)
    over = threading.Event()

    def guard():
        while not over.wait(WATCH):
            if crawls():
                note("too slow, looking for a better server")
                process.terminate()
                return
    if crawls:
        threading.Thread(target=guard, daemon=True).start()
    lines = []
    for line in process.stdout:
        lines.append(line.rstrip("\n"))
        del lines[:-KEPT_LINES]
    code = process.wait()
    over.set()
    if status:
        status.join()
    return code, lines


def once(argv, span=None):
    code, lines = listen(argv, span)
    if code != 0:
        raise Stopped(core.cause(lines), lines)
    return lines


def size_of(folder):
    total = 0
    for top, _, files in os.walk(folder):
        for name in files:
            try:
                total += os.lstat(os.path.join(top, name)).st_size
            except OSError:
                pass    # apt renames a file once it is complete
    return total


class Servers:
    """The mirror lists of the new system, best first."""

    def __init__(self, root):
        self.root, self.best = root, 0

    def path(self, name):
        return os.path.join(self.root, name)

    def order(self, bad=()):
        """Measures them all again; the ones that gave a wrong or no file go last."""
        with open(LIST, encoding="utf-8") as f:
            urls, self.best = mirrors.measure(mirrors.servers(f.read()))
        write(self.path(RAYE), mirrors.written(mirrors.after(urls, bad)))
        note(f"Raye from {urls[0]}, {self.best / 1000:.0f} kB/s")
        if os.path.exists(self.path(RANK.lstrip("/"))):
            if os.path.exists(self.path(SPEEDS)):
                os.unlink(self.path(SPEEDS))
            listen(["timeout", "60", *in_root(self.root, RANK, "--refresh")])
        for name in UBUNTU:
            if bad and os.path.exists(self.path(name)):
                with open(self.path(name), encoding="utf-8") as f:
                    urls = mirrors.servers(f.read())
                write(self.path(name), mirrors.written(mirrors.after(urls, bad)))


def patiently(argv, folder, span=None, clear=None, servers=None):
    """Again and again while the line is only gone for now, or while a server
    that hasn't been tried first may still have the file."""
    wait = core.Patience(PATIENCE, time.monotonic())
    bad, refused = set(), 0
    while True:
        if clear:
            clear()
        pace = mirrors.Pace(servers.best) if servers and span else None
        code, lines = listen(argv, span, pace and (lambda: pace.crawls(size_of(folder))))
        if code == 0:
            return lines
        slow = code == -signal.SIGTERM
        why = core.NET if slow else core.cause(lines)
        fresh = mirrors.blamed(lines) - bad
        bad |= fresh
        pause = wait.pause(size_of(folder), time.monotonic())
        if why == core.MISSING:
            # every server was asked by apt itself; once more in another order
            refused += 1
            pause = None if refused > 2 or not fresh else pause
        elif why == core.SIGNATURE and servers and fresh:
            # apt stops at a wrong signature: the next server goes first
            pause = 0
        elif why not in core.PASSING:
            pause = None
        if pause is None:
            raise Stopped(why, lines)
        libcalamares.utils.warning(f"rayefetch: {'slow' if slow else why}, again in {pause} s")
        time.sleep(0 if slow else pause)
        if servers:
            servers.order(bad if why in (core.MISSING, core.CHANGED, core.SIGNATURE) else ())


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, mode)


def finished(root, part):
    return os.path.exists(os.path.join(root, DONE, part))


def finish(root, part):
    write(os.path.join(root, DONE, part), "")


def bootstrap(root):
    """The smallest system with apt, made beside and then moved in: the new
    disk already has /boot, /home and the kernel's folders mounted."""
    if finished(root, "base"):
        return
    made = os.path.join(root, ".raye-netinstall")

    def clear():
        if os.path.isdir(made):
            shutil.rmtree(made)
    argv = ["mmdebstrap", "--mode=root", "--variant=minbase", "--components=main restricted universe multiverse",
            "--keyring=/usr/share/keyrings/ubuntu-archive-keyring.gpg", "--include=" + ",".join(BASE),
            "--aptopt=Acquire::Retries \"3\"", SUITE, made, os.path.join(HERE, "bootstrap.list")]
    patiently(argv, made, clear=clear)
    for name in ("etc/apt/sources.list", "etc/apt/apt.conf.d/99mmdebstrap", "etc/resolv.conf", "etc/hostname"):
        try:
            os.unlink(os.path.join(made, name))
        except FileNotFoundError:
            pass
    # where the first packages came from; configure() writes the real ones
    shutil.rmtree(os.path.join(made, "etc/apt/sources.list.d"), ignore_errors=True)
    once(["rsync", "-aHAX", "--exclude=/proc", "--exclude=/sys", "--exclude=/dev", "--exclude=/run", made + "/", root])
    clear()
    finish(root, "base")


def configure(root):
    """apt as raye-release leaves it: that package brings the same files later."""
    shutil.copytree(os.path.join(HERE, "apt"), root, dirs_exist_ok=True)
    resolv = os.path.join(root, "etc/resolv.conf")
    if not os.path.lexists(resolv):
        os.symlink("../run/systemd/resolve/stub-resolv.conf", resolv)
    # Raye's mirror tool asks the servers of the PC's own country first
    values = libcalamares.globalstorage
    zone = "/".join(filter(None, (values.value("locationRegion"), values.value("locationZone"))))
    clock = os.path.join(root, "etc/localtime")
    if zone and os.path.isfile(os.path.join(root, "usr/share/zoneinfo", zone)):
        if os.path.lexists(clock):
            os.unlink(clock)
        os.symlink("/usr/share/zoneinfo/" + zone, clock)
    write(os.path.join(root, NO_START), "#!/bin/sh\nexit 101\n", 0o755)


def own_sources(root):
    """The new system's sources, with Raye's servers in the measured order."""
    kept = os.path.join(root, SOURCES)
    shutil.copytree(os.path.join(root, "etc/apt/sources.list.d"), kept, dirs_exist_ok=True)
    path = os.path.join(kept, "raye.sources")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    write(path, text.replace("mirror+file:/etc/apt/mirrors/raye.list", "mirror+file:/" + RAYE))


def in_root(root, *argv):
    return ["chroot", root, *argv]


def install(root, names, load, put, servers):
    """Everything on the disk first, then the install, which needs no line."""
    archives = os.path.join(root, "var/cache/apt/archives")
    patiently(in_root(root, *APT, "--download-only", "install", *names), archives, load, servers=servers)
    os.makedirs(os.path.join(root, QUIET), exist_ok=True)
    write(os.path.join(root, QUIET, "locale-gen"), "#!/bin/sh\nexit 0\n", 0o755)
    # one flush at the end (run) in place of one for each package
    once(in_root(root, *APT, "-o", "Dpkg::Options::=--force-unsafe-io", "-o", f"DPkg::Path=/{QUIET}:{PATH}",
                 "--no-download", "install", *names), put)


def keep_files(root, names, folder, servers):
    """Packages the normal image carries as files, not installed."""
    where = os.path.join(root, folder)
    os.makedirs(where, exist_ok=True)
    patiently(in_root(root, "sh", "-ec", 'cd "$1"; shift; exec "$@"', "sh", "/" + folder, *APT, "download", *names), where,
              servers=servers)


def behind(root, metas):
    """The packages the "newest kernel" names stand for today."""
    names = []
    for meta in metas:
        shown = once(in_root(root, "apt-cache", "-o", "Dir::Etc::sourceparts=/" + SOURCES, "depends", meta))
        names += core.versioned(shown)
    if not names:
        raise Stopped(core.BROKEN, ["no Raye kernel in the archive"])
    return names


def grub_for_bios(root, servers):
    version = subprocess.run(in_root(root, "dpkg-query", "-W", "-f=${Version}", "grub-pc-bin"),
                             capture_output=True, text=True)
    if version.returncode != 0 or not version.stdout:
        raise Stopped(core.BROKEN, ["grub-pc-bin is not installed"])
    keep_files(root, [f"grub-pc={version.stdout}", "grub-gfxpayload-lists"], "usr/share/raye/grub-pc", servers)


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def check(root):
    """Nothing half installed, nothing of the live system."""
    broken = once(in_root(root, "dpkg", "--audit"))
    if any(line.strip() for line in broken):
        raise Stopped(core.BROKEN, broken)
    shown = once(in_root(root, "dpkg-query", "-W", "-f=${Package}\n"))
    strays = sorted(set(shown) & set(core.packages(read("live-only.list"))))
    if strays:
        raise Stopped(core.BROKEN, ["live packages on the new system: " + " ".join(strays)])


def fetch(root, system):
    names = core.packages(read(system + ".list"))
    bootstrap(root)
    libcalamares.job.setprogress(0.04)
    configure(root)
    own_sources(root)
    servers = Servers(root)
    servers.order()
    lists = os.path.join(root, "var/lib/apt/lists")
    update = in_root(root, *APT, "-o", "APT::Update::Error-Mode=any", "update")
    patiently(update, lists, servers=servers)
    # its pins keep snapd and Ubuntu's Firefox out of what comes next, and
    # its tool ranks Ubuntu's mirrors for the PC's country
    install(root, ["raye-release"], None, None, servers)
    own_sources(root)
    servers.order()
    patiently(update, lists, servers=servers)
    install(root, names, (0.06, 0.55), (0.55, 0.95), servers)
    keep_files(root, behind(root, core.packages(read("kernel.list"))), "usr/share/raye/kernel/debs", servers)
    grub_for_bios(root, servers)
    once(in_root(root, "locale-gen", *read("locales").split()))
    check(root)
    once(in_root(root, "apt-get", "clean"))
    # these were read from this step's own sources
    for name in os.listdir(lists):
        path = os.path.join(lists, name)
        if os.path.isfile(path):
            os.unlink(path)
    os.unlink(os.path.join(root, NO_START))
    shutil.rmtree(os.path.join(root, DONE))
    # the step that adds the language's packages asks for it
    libcalamares.globalstorage.insert("hasInternet", True)


def written(root, kernel, names):
    """What the disk did not keep: apt's files are still in memory when it ends."""
    unflushed = disk.flush(root)
    lost = unflushed + disk.lost_writes(kernel.lines(), names)
    if lost:
        raise Stopped(core.FULL if any("No space left" in line for line in unflushed) else core.DISK, lost)


def lend(root):
    names = lent.programs()
    gone = lent.nowhere(root, names)
    if gone:
        raise Stopped(core.PROGRAM, ["E: not in this Setup: " + name for name in gone])
    note("lent: " + " ".join(lent.lend(root, names)))


def end(root, system):
    """After Setup's own steps, before its last ones."""
    lent.take_back(root)
    try:
        wrong = ready.lacks(root, os.path.isdir(EFI))
        if wrong:
            raise Stopped(core.START, ["E: " + line for line in wrong])
        check(root)
    except Stopped as why:
        return refusal(why.code, why.lines, system, root)
    # what an update leaves to the next start is done: without this mark the
    # first start builds the list of libraries again. It is only slower then.
    code, lines = listen(in_root(root, UPDATE_DONE))
    if code != 0:
        note(f"{UPDATE_DONE}: {code} " + " ".join(lines[-3:]))
    return None


def refusal(code, lines, system, root):
    words = TEXT[chosen(CHOICES, "lang", TEXT, "en")]
    size = disk.gigabytes
    said = words[code].replace("%1", ", ".join(core.lost_files(lines)[:3]) or "?")
    said = said.replace("%2", size(NEEDS[system]))
    if "%3" in said:
        said = said.replace("%3", size(disk.free_bytes(root)))
    errors = [line for line in lines if line.startswith(("E:", "dpkg:"))][:3] or lines[-3:]
    libcalamares.utils.warning(f"rayefetch: {code}: {said}")
    return (words["title"], "\n".join([said, code, *errors]))


def run():
    root = libcalamares.globalstorage.value("rootMountPoint")
    system = chosen(SYSTEM, "system", tuple(NEEDS), "full")
    # without the mount the download would fill the live system's memory
    if not root or not os.path.ismount(root):
        return refusal(core.UNKNOWN, [f"not mounted: {root}"], system, "/")
    if (libcalamares.job.configuration or {}).get("end"):
        return end(root, system)
    if disk.media_is_bad():
        return refusal(core.STICK, ["checksum"], system, root)
    # a second try finds the room already used by the first
    if not os.path.isdir(os.path.join(root, DONE)) and disk.free_bytes(root) < NEEDS[system]:
        return refusal(core.FULL, [], system, root)
    names = disk.target_names(root)
    kernel = disk.KernelLog()
    try:
        fetch(root, system)
        lend(root)
        written(root, kernel, names)
    except Stopped as why:
        for line in why.lines[-60:]:
            libcalamares.utils.debug("rayefetch: " + line)
        lost = disk.lost_writes(kernel.lines(), names)
        # apt blames a package when the disk under it is dying
        return refusal(core.DISK if lost else why.code, why.lines + lost, system, root)
    except (OSError, ValueError) as no:
        code = core.cause([f"E: {no}"])
        return refusal(code, [str(no)], system, root)
    return None
