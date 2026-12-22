# SPDX-License-Identifier: GPL-3.0-or-later
"""What the net install decides from apt's words. Nothing here runs a command."""
import re
from urllib.parse import unquote

NET = "FETCH-NET"
MISSING = "FETCH-MISSING"
CHANGED = "FETCH-CHANGED"
SIGNATURE = "FETCH-SIGNATURE"
# the disk's own troubles keep the names strings.js already has advice for
FULL = "COPY-FULL"
DISK = "COPY-DISK"
STICK = "COPY-STICK"
BROKEN = "FETCH-BROKEN"
UNKNOWN = "FETCH-UNKNOWN"
# a program of Setup is in neither system; the new system would not start
PROGRAM = "SETUP-PROGRAM"
START = "SETUP-START"

# worth waiting for: the line may come back, or a mirror may finish its update
PASSING = (NET, CHANGED)

SIGNS = (
    (FULL, re.compile(r"No space left on device|You don't have enough free space")),
    (DISK, re.compile(r"Input/output error|Read-only file system")),
    (SIGNATURE, re.compile(r"is not signed|NO_PUBKEY|EXPKEYSIG|BADSIG|REVKEYSIG|cannot be authenticated|"
                           r"[Ss]ignatures? (?:couldn't be verified|were invalid)")),
    (CHANGED, re.compile(r"Hash Sum mismatch|File has unexpected size|Mirror sync in progress|"
                         r"does not have the expected|Release file .* is not valid yet")),
    (MISSING, re.compile(r"\b404\b")),
    (NET, re.compile(r"Could not resolve|Temporary failure resolving|Could not connect|Cannot initiate the connection|"
                     r"Connection (?:failed|timed out|refused|reset)|Network is unreachable|No route to host|"
                     r"Error reading from server|Failed to fetch|Some index files failed to download|"
                     r"TLS connection|handshake|\b50[0234]\b")),
    (BROKEN, re.compile(r"Unmet dependencies|unmet dependencies|Unable to (?:locate|correct)|held broken packages|"
                        r"Sub-process /usr/bin/dpkg returned an error|has no installation candidate")),
)
FETCH = re.compile(r"^E: Failed to fetch (\S+)\s*(.*)")
DOWNLOAD = re.compile(r"^dlstatus:[^:]*:([\d.]+):")
INSTALL = re.compile(r"^pmstatus:[^:]*(?::[a-z0-9]+)?:([\d.]+):")
PACKAGE = re.compile(r"[a-z0-9][a-z0-9+.-]+")


def cause(lines):
    """The code that names the trouble; the first sign in SIGNS wins."""
    errors = [line for line in lines if line.startswith(("E:", "W:", "Err:", "dpkg:")) or line.startswith("  ")]
    for code, sign in SIGNS:
        if any(sign.search(line) for line in errors):
            return code
    return UNKNOWN


def lost_files(lines):
    """Names of the files no server gave, without the signed part of an address."""
    names = []
    for line in lines:
        found = FETCH.match(line)
        if found:
            name = unquote(found[1].split("?")[0].rstrip("/").rsplit("/", 1)[-1])
            if name not in names:
                names.append(name)
    return names


def progress(line, span):
    """Share of the whole step for an apt status line, None for another line."""
    start, end = span
    found = DOWNLOAD.match(line) or INSTALL.match(line)
    if not found:
        return None
    return start + (end - start) * min(float(found[1]), 100.0) / 100.0


def packages(text):
    """The names in a package list: one a line, "#" starts a remark."""
    names = [line.split("#")[0].strip() for line in text.splitlines()]
    names = [name for name in names if name]
    for name in names:
        if not PACKAGE.fullmatch(name):
            raise ValueError(f"not a package name: {name!r}")
    if not names:
        raise ValueError("the package list is empty")
    return names


def versioned(lines):
    """From "apt-cache depends linux-image-raye": the kernel packages that
    carry a version in their name."""
    found = (re.match(r"\s*\|?Depends: (linux-[a-z-]+-\d[a-z0-9.+-]*)$", line) for line in lines)
    return [name[1] for name in found if name]


class Patience:
    """How long a download is tried again: until nothing new came for `limit`
    seconds. Bytes that arrive start the wait over, so a slow line is never
    given up on while it moves."""

    def __init__(self, limit, now):
        self.limit, self.since, self.most, self.tries = limit, now, -1, 0

    def pause(self, have, now):
        """Seconds to wait before the next try, None to give up."""
        if have > self.most:
            self.most, self.since, self.tries = have, now, 0
        if now - self.since >= self.limit:
            return None
        self.tries += 1
        return min(2 ** self.tries, 30)
