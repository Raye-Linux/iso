# SPDX-License-Identifier: GPL-3.0-or-later
"""What the publish tools share: release.conf, checksums, signing, and
the guest agent path to the GitHub machine."""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import pathlib
import re
import shlex
import subprocess
import time
import urllib.parse

import raye_pages

HERE = pathlib.Path(__file__).resolve().parent
CONF = HERE / "release.conf"
KEYRING = HERE.parent / "packages/raye-base/keyring/raye-archive-keyring.gpg"


class PublishError(Exception):
    pass


def settings(path=CONF, env=None, local=None):
    """release.conf as a dict. release.local.conf next to it (not in git)
    overrides it for one machine, and an environment variable of the same
    name wins over both."""
    env = os.environ if env is None else env
    if local is None:
        local = pathlib.Path(path).with_name("release.local.conf") if path == CONF else None
    conf = {}
    lines = list(enumerate(pathlib.Path(path).read_text().splitlines(), 1))
    if local is not None and pathlib.Path(local).exists():
        lines += [(n, l) for n, l in enumerate(pathlib.Path(local).read_text().splitlines(), 1)]
    for n, line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not key.isidentifier():
            raise PublishError(f"{path}:{n}: not KEY=VALUE")
        conf[key] = value.strip()
    for key in conf:
        if env.get(key):
            conf[key] = env[key]
    return conf


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def human(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1000 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1000


# ------------------------------------------------------------------ signing

def _gpg(conf, *args):
    env = dict(os.environ, GNUPGHOME=conf["GNUPGHOME"])
    p = subprocess.run(["gpg", "--batch", "--yes", "--quiet", *args], env=env,
                       capture_output=True, text=True)
    if p.returncode:
        raise PublishError("gpg: " + (p.stderr.strip() or f"exit {p.returncode}"))
    return p.stdout


def have_key(conf):
    # a missing GNUPGHOME would be created empty by gpg: look first
    if not os.path.isdir(conf["GNUPGHOME"]):
        return False
    try:
        _gpg(conf, "--list-secret-keys", conf["SIGNING_KEY"])
    except PublishError:
        return False
    return True


def _signer(conf):
    # the trailing ! makes gpg use exactly this subkey
    return ["--local-user", conf["SIGNING_KEY"] + "!", "--digest-algo", "SHA512"]


def sign_detached(conf, path, out):
    _gpg(conf, *_signer(conf), "--armor", "--detach-sign", "--output", str(out), str(path))


def sign_binary(conf, path, out):
    _gpg(conf, *_signer(conf), "--detach-sign", "--output", str(out), str(path))


def clearsign(conf, path, out):
    _gpg(conf, *_signer(conf), "--clearsign", "--output", str(out), str(path))


def verify(keyring, signature, data=None):
    """True when gpgv accepts the signature with only this keyring."""
    cmd = ["gpgv", "--keyring", str(keyring), str(signature)]
    if data is not None:
        cmd.append(str(data))
    return subprocess.run(cmd, capture_output=True).returncode == 0


# ------------------------------------------------------- what may go out

# The apt tree is public. Only package files and their indexes belong in
# it: an image (the owner's rule: the packages may be public, the ISO not)
# or anything that looks like secret key material must never get there,
# whatever it is named.
TREE_TOP = {"dists", "pool", ".nojekyll", raye_pages.INDEX}
POOL_SUFFIXES = (".deb", ".dsc", ".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst",
                 ".diff.gz", ".tar.gz.asc", ".tar.xz.asc", ".tar.bz2.asc")
FILE_LIMIT = 2 * 1000 * 1000 * 1000   # no package file this big, on any mirror
GITHUB_FILE_LIMIT = 100 * 1000 * 1000 # GitHub refuses a file this big: such a package stays on R2
TREE_LIMIT = 950 * 1000 * 1000        # the GitHub Pages copy stays under this (GitHub stops at 1 GB)
TREE_WARN = 900 * 1000 * 1000         # from here a publish says that it is nearly full
R2_ONLY_POOLS = ("raye-wine",)        # Raye WinLayer: its big packages stay on R2 only
R2_ONLY_MIN = 10 * 1000 * 1000        # from this size, for the folders above
R2_ONLY_SOURCE_MIN = 1000 * 1000      # from this size, for every source file
R2_ONLY_FILES = ("linux-image-", "linux-headers-", "linux-modules-")   # with R2_ONLY_MARK in the name:
R2_ONLY_MARK = "v3-raye_"                                              # the x86-64-v3 kernel and its modules
R2_ONLY_NVIDIA = "linux-modules-nvidia-"   # about 95 MB more with each kernel, but for:
GITHUB_NVIDIA = re.compile(r"linux-modules-nvidia-\d+-open-(\d.+-raye)")   # the newest for Stable's kernel, 20 MB each
GITHUB_GRACE_HOURS = 12               # a .deb no list names any more leaves the GitHub copy then (R2 keeps it longer)
SECRET_MARKERS = (b"PRIVATE KEY BLOCK-----", b"PRIVATE KEY-----",
                  b"OPENSSH PRIVATE KEY", b"R2_SECRET_ACCESS_KEY")
SECRET_PARTS = {"private-keys-v1.d", "openpgp-revocs.d", "pubring.kbx", "trustdb.gpg",
                "raye-keys", "gnupg", ".gnupg", "r2.env"}
SECRET_SUFFIXES = (".key", ".pem", ".p12", ".sec", ".kbx")
ISO_OFFSETS = (0x8001, 0x8801, 0x9001)  # where ISO 9660 writes "CD001"


def _is_iso(path):
    with open(path, "rb") as f:
        for off in ISO_OFFSETS:
            f.seek(off)
            if f.read(5) == b"CD001":
                return True
    return False


def _openpgp_secret(head):
    """True when the file starts with an OpenPGP secret (sub)key packet."""
    if not head or not head[0] & 0x80:
        return False
    tag = head[0] & 0x3F if head[0] & 0x40 else (head[0] >> 2) & 0x0F
    return tag in (5, 7)


def _has_marker(path):
    tail = b""
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            chunk = tail + block
            if any(m in chunk for m in SECRET_MARKERS):
                return True
            tail = chunk[-64:]
    return False


# One apt tree, one suite per update channel (Raye Insider): Stable is the
# configured SUITE, then -public-beta, -beta and -dev.
CHANNEL_ENDINGS = ("", "-public-beta", "-beta", "-dev")


def channel_suites(suite):
    """The suites of every update channel, Stable first."""
    base = suite
    for ending in CHANNEL_ENDINGS[1:]:
        if base.endswith(ending):
            base = base[:-len(ending)]
    return [base + ending for ending in CHANNEL_ENDINGS]


def listed_packages(tree):
    """{suite: [the fields of each package its lists name]}."""
    found = {}
    for path in sorted(pathlib.Path(tree).glob("dists/*/*/binary-*/Packages")):
        suite = path.relative_to(tree).parts[1]
        for text in path.read_text(encoding="utf-8").split("\n\n"):
            fields = dict(line.split(": ", 1) for line in text.splitlines()
                          if ": " in line and not line.startswith(" "))
            if "Filename" in fields:
                found.setdefault(suite, []).append(fields)
    return found


def _newest(packages):
    """{name: the fields of its newest version}."""
    newest = {}
    for fields in packages:
        have = newest.get(fields["Package"])
        if have is None or subprocess.run(["dpkg", "--compare-versions", fields["Version"],
                                           "gt", have["Version"]]).returncode == 0:
            newest[fields["Package"]] = fields
    return newest


def github_nvidia(listed):
    """(Stable's kernel or "", {package: file} of its newest open NVIDIA
    modules). The GitHub copy has these: without them a PC that cannot reach
    R2 never finishes an update of its driver that was cut half way."""
    stable = [suite for suite in listed if not suite.endswith(CHANNEL_ENDINGS[1:])]
    modules, kernel = {}, ""
    for suite in stable:
        wanted = [f for f in listed[suite] if f["Package"] == "linux-image-raye" or GITHUB_NVIDIA.fullmatch(f["Package"])]
        newest = _newest(wanted)
        depends = newest.pop("linux-image-raye", {}).get("Depends", "")
        match = re.match(r"linux-image-(\S+-raye)\b", depends)
        kernel = match[1] if match else ""
        modules.update((name, f["Filename"]) for name, f in newest.items()
                       if GITHUB_NVIDIA.fullmatch(name)[1] == kernel)
    return kernel, modules


def r2_only(tree, now=None):
    """The package files the GitHub copy leaves out, relative to the tree: R2
    keeps them. They are the ones of stays_on_r2, but for github_nvidia, and
    the .debs no channel lists any more: GITHUB_GRACE_HOURS after they left
    the lists (their file's time), or sooner, the oldest first, when the copy
    would pass TREE_WARN with them. So an old version never stops a publish.
    A PC reads R2 first; while R2 is down, only these fail to download."""
    tree = pathlib.Path(tree)
    if not (tree / "pool").is_dir():
        return []
    listed = listed_packages(tree)
    named = {f["Filename"] for packages in listed.values() for f in packages}
    carried = set(github_nvidia(listed)[1].values())
    oldest = (time.time() if now is None else now) - GITHUB_GRACE_HOURS * 3600

    left_out, retired, total = [], [], 0
    for rel, size in _files(tree):
        if stays_on_r2(rel, size) and not (rel in carried and size < GITHUB_FILE_LIMIT):
            left_out.append(rel)
        elif named and rel.startswith("pool/") and rel.endswith(".deb") and rel not in named:
            retired.append(((tree / rel).stat().st_mtime, rel, size))
        else:
            total += size
    for at, rel, size in sorted(retired, reverse=True):     # the youngest first
        if at < oldest or total + size > TREE_WARN:
            left_out.append(rel)
        else:
            total += size
    return sorted(left_out)


def stays_on_r2(rel, size):
    """True for a pool file the GitHub Pages copy leaves out for its name and
    size (r2_only has the whole rule): 100 MB or more,
    one of Raye WinLayer's big packages (R2_ONLY_POOLS, R2_ONLY_MIN), a big
    package of the x86-64-v3 kernel (R2_ONLY_FILES, R2_ONLY_MARK), a kernel's
    NVIDIA modules (R2_ONLY_NVIDIA), or a source file (anything in the pool
    that is not a .deb) from R2_ONLY_SOURCE_MIN."""
    parts = rel.split("/")
    if parts[0] != "pool":
        return False
    if not parts[-1].endswith(".deb"):
        return size >= R2_ONLY_SOURCE_MIN
    v3_kernel = parts[-1].startswith(R2_ONLY_FILES) and R2_ONLY_MARK in parts[-1]
    return size >= GITHUB_FILE_LIMIT or (size >= R2_ONLY_MIN and (
        v3_kernel or parts[-1].startswith(R2_ONLY_NVIDIA) or (len(parts) > 3 and parts[3] in R2_ONLY_POOLS)))


def sources_line(base):
    """Where the full sources are: said on the GitHub copy, which has only the small ones."""
    return f"The full sources of every package are at {base}/"


def moved_page(rels, base):
    """The GitHub copy's "not found" page: where the files are that it leaves out."""
    rows = "\n".join(f'<li><a href="{base}/{urllib.parse.quote(rel)}">{html.escape(rel.rsplit("/", 1)[-1])}</a></li>'
                     for rel in rels)
    body = ("<h1>Not in this copy</h1>\n"
            f'<p>This is the second copy of the Raye package archive. The full one is <a href="{base}/">{base}</a>. '
            f"{html.escape(sources_line(base))}</p>\n"
            "<p>These files are only there:</p>\n"
            f"<ul>\n{rows}\n</ul>")
    return raye_pages.page("Not in this copy", body)


TOO_FULL = ", too full: this will be refused"


def github_room(tree, more=()):
    """One line for whoever publishes: how full the GitHub copy is, with the
    files of `more` [(file, its path in the tree)] added. The
    old versions in the copy do not count when something comes: they make
    room for it. About 20 MB too high for a new NVIDIA branch that Stable
    does not get, too low by the modules of a new kernel for Stable."""
    tree = pathlib.Path(tree)
    coming = {rel: pathlib.Path(src).stat().st_size for src, rel in more if not (tree / rel).is_file()}
    kernel, modules = github_nvidia(listed_packages(tree))

    def added(rel, n):
        name = rel.rsplit("/", 1)[-1].split("_", 1)[0]
        match = GITHUB_NVIDIA.fullmatch(name)
        if match and match[1] == kernel and n < GITHUB_FILE_LIMIT:
            # a newer one takes the place of the one there
            return max(0, n - (tree / modules[name]).stat().st_size) if name in modules else n
        return 0 if stays_on_r2(rel, n) else n
    size = github_size(tree, old_versions=not coming) + sum(added(rel, n) for rel, n in coming.items())
    line = f"GitHub copy: {human(size)} of {human(TREE_LIMIT)}"
    if size >= TREE_LIMIT:
        return line + TOO_FULL
    return line + (", nearly full" if size >= TREE_WARN else "")


def _files(tree):
    tree = pathlib.Path(tree)
    return [(p.relative_to(tree).as_posix(), p.stat().st_size) for p in tree.rglob("*") if p.is_file()]


def github_size(tree, old_versions=True):
    """What the GitHub Pages copy of the tree weighs: the tree without
    r2_only(), and without any old version when `old_versions` is False."""
    left_out = set(r2_only(tree, None if old_versions else math.inf))
    return sum(size for rel, size in _files(tree) if rel not in left_out)


def audit_channels(tree, conf, keyring=None):
    """audit_tree for every channel suite: a mirror never goes out with a
    channel missing, or a PC on that channel fails its apt update."""
    keyring = keyring or KEYRING
    problems = []
    for suite in channel_suites(conf["SUITE"]):
        if not (pathlib.Path(tree) / "dists" / suite).is_dir():
            problems.append(f"dists/{suite} is missing: publish every update channel "
                            f"(publish-repo --suite {suite}) before a mirror")
            continue
        for p in audit_tree(tree, suite, keyring):
            if p not in problems:
                problems.append(p)
    return problems


def audit_tree(tree, suite, keyring=KEYRING, signed=True):
    """Problems that forbid publishing this tree; [] when it may go out.

    Checks every file (an image, secret key material, sizes) and that the
    suite is signed by the shipped keyring, over the very Release that is
    in the tree.
    """
    tree = pathlib.Path(tree)
    problems, total = [], 0
    if not tree.is_dir():
        return [f"{tree}: no such folder"]
    left_out = set(r2_only(tree))
    for top in sorted(tree.iterdir()):
        if top.name not in TREE_TOP:
            problems.append(f"{top.name}: not part of an apt tree")
    for path in sorted(tree.rglob("*")):
        rel = path.relative_to(tree).as_posix()
        low = rel.lower()
        if path.is_symlink():
            problems.append(f"{rel}: a symbolic link")
            continue
        parts = low.split("/")
        if (any(p in SECRET_PARTS or p.startswith("secring") for p in parts)
                or low.endswith(SECRET_SUFFIXES)):
            problems.append(f"{rel}: the name of a key or secret file")
        if not path.is_file():
            continue
        size = path.stat().st_size
        if rel not in left_out:
            total += size   # what the GitHub copy weighs: r2_only() stays out of it
        if low.endswith((".iso", ".img", ".qcow2")) or ".iso." in parts[-1]:
            problems.append(f"{rel}: an image file name")
        if size >= FILE_LIMIT:
            problems.append(f"{rel}: {human(size)}, no package file of 2 GB or more")
        elif size >= GITHUB_FILE_LIMIT and not rel.startswith("pool/"):
            problems.append(f"{rel}: {human(size)}, GitHub refuses files of 100 MB or more")
        page = parts[-1] == raye_pages.INDEX
        if page and not raye_pages.is_folder_page(path):
            problems.append(f"{rel}: not a folder page")
        elif rel.startswith("pool/") and not page and not low.endswith(POOL_SUFFIXES):
            problems.append(f"{rel}: not a package file")
        with open(path, "rb") as f:
            head = f.read(4)
        if size > 0x8006 and _is_iso(path):
            problems.append(f"{rel}: an ISO 9660 image")
        if _openpgp_secret(head) or _has_marker(path):
            problems.append(f"{rel}: secret key material")
    if total >= TREE_LIMIT:
        problems.append(f"the GitHub copy of the tree is {human(total)}, it "
                        f"must stay under {human(TREE_LIMIT)} (GitHub stops at 1 GB): "
                        "take a package out, or keep a big one on R2 (r2_only)")
    if not signed:
        return problems
    suite_dir = tree / "dists" / suite
    release, inrelease, detached = (suite_dir / n for n in ("Release", "InRelease", "Release.gpg"))
    if not release.is_file():
        problems.append(f"dists/{suite}/Release is missing")
    elif not (inrelease.is_file() and detached.is_file()):
        problems.append(f"dists/{suite}: Release is not signed (InRelease or Release.gpg missing)")
    else:
        signed = subprocess.run(["gpgv", "--keyring", str(keyring), "--output", "-", str(inrelease)],
                                capture_output=True)
        if signed.returncode:
            problems.append(f"dists/{suite}/InRelease does not verify with {keyring.name}")
        elif signed.stdout != release.read_bytes():
            problems.append(f"dists/{suite}/InRelease does not sign the Release that is there")
        if not verify(keyring, detached, release):
            problems.append(f"dists/{suite}/Release.gpg does not verify with {keyring.name}")
    return problems


# ------------------------------------------------------ the GitHub machine

def github_local(conf):
    """GITHUB_VM=local: the GitHub key is on this machine, held by the user
    GITHUB_USER (gh); jobs run as that user, no VM in between (since
    2026-12-01 the GitHub VM 115 is gone, pushes leave from VM 114)."""
    return str(conf.get("GITHUB_VM", "")).strip() == "local"


def local_exec(conf, script, timeout=60):
    """Runs a shell script as the GitHub user on this machine: (exit code, output)."""
    user = conf.get("GITHUB_USER") or "gh"
    p = subprocess.run(["sudo", "-u", user, "-H", "sh", "-c", script], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=timeout, cwd="/")
    return p.returncode, p.stdout + p.stderr


def guest_exec(conf, script, timeout=60):
    """Runs a shell script on the GitHub VM through the Proxmox guest agent.

    Returns (exit code, output). There is no ssh into that VM: the guest
    agent on the host is the way in, and the GitHub login never leaves it.
    """
    if github_local(conf):
        return local_exec(conf, script, timeout)
    remote = (f"qm guest exec {int(conf['GITHUB_VM'])} --timeout {int(timeout)} -- "
              f"sh -c {shlex.quote(script)}")
    p = subprocess.run(["ssh", "-o", "BatchMode=yes", conf.get("GITHUB_HOST", "hypervisor"), remote],
                       capture_output=True, text=True, timeout=timeout + 30)
    if p.returncode:
        raise PublishError("guest agent: " + (p.stderr.strip() or f"exit {p.returncode}"))
    answer = json.loads(p.stdout)
    out = answer.get("out-data", "") + answer.get("err-data", "")
    return answer.get("exitcode", 1), out
