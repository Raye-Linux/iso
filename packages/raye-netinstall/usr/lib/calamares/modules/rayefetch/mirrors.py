# SPDX-License-Identifier: GPL-3.0-or-later
"""Which server the files come from. One list names them all, in apt's own
form (/etc/apt/mirrors/raye.list); here they are timed and put in order. No
server is ever trusted for it: apt checks each file against the signed index."""
import email.utils
import gzip
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

SUITE = "resolute"
INDEX = f"dists/{SUITE}/main/binary-amd64/Packages.gz"
SECONDS = 4
SAMPLE = 4 * 1024 * 1024
SERVER = re.compile(r"^(https?://[A-Za-z0-9._:/~+-]+?)/*(?:\s|$)")
HOST = re.compile(r"^(?:E: Failed to fetch|Err:\d+) https?://([^/\s]+)", re.M)


def servers(text):
    """The addresses of a mirror list, in its order."""
    found = []
    for line in text.splitlines():
        match = SERVER.match(line.strip())
        if match and match[1] + "/" not in found:
            found.append(match[1] + "/")
    return found


def written(urls):
    return "".join(f"{url}\tpriority:{at}\n" for at, url in enumerate(urls, 1))


def dated(release):
    """Seconds since 1970 of a Release file, 0 without a date."""
    found = re.search(r"^Date: (.+)$", release, re.M)
    try:
        return email.utils.parsedate_to_datetime(found[1]).timestamp() if found else 0
    except ValueError:
        return 0


def curl(url, *options, text=True):
    done = subprocess.run(["curl", "-fsS", "-L", "--proto", "=http,https", "--connect-timeout", str(SECONDS),
                           "--max-time", str(SECONDS), *options, url],
                          stdin=subprocess.DEVNULL, capture_output=True)
    return done.stdout.decode("utf-8", "replace") if text else done.stdout


def sample(index):
    """The smallest package big enough to time a server with."""
    found = []
    for block in index.split("\n\n"):
        size, name = re.search(r"^Size: (\d+)$", block, re.M), re.search(r"^Filename: ([\w./+~%-]+)$", block, re.M)
        if size and name and int(size[1]) >= SAMPLE and ".." not in name[1]:
            found.append((int(size[1]), name[1]))
    return min(found)[1] if found else INDEX


def date_of(url):
    return dated(curl(f"{url}dists/{SUITE}/InRelease", "-r", "0-2047"))


def speed_of(url, name):
    # what arrived in the time counts, a whole sample or not
    said = curl(url + quote(name), "-r", f"0-{SAMPLE - 1}", "-o", "/dev/null", "-w", "%{speed_download}").strip()
    try:
        return float(said)
    except ValueError:
        return 0.0


def index_of(url):
    try:
        return gzip.decompress(curl(url + INDEX, text=False)).decode("utf-8", "replace")
    except (OSError, EOFError):
        return ""


def best_first(urls, seen):
    """The up-to-date servers, fastest first; then those with an older index;
    then the silent ones. None is dropped: it may be back in a minute."""
    newest = max((seen[url][0] for url in urls), default=0)

    def rank(url):
        date, speed = seen[url]
        return (0 if date and date == newest else 1 if date else 2, -speed)
    return sorted(urls, key=rank)


def measure(urls, date=date_of, index=index_of, speed=speed_of):
    """(the servers in order, the speed of the first). They are timed one
    after the other: at once they would share the line."""
    if not urls:
        return [], 0
    with ThreadPoolExecutor(len(urls)) as pool:
        dates = dict(zip(urls, pool.map(date, urls)))
    alive = sorted((url for url in urls if dates[url]), key=lambda url: -dates[url])
    name = sample(index(alive[0])) if alive else INDEX
    seen = {url: (dates[url], speed(url, name) if dates[url] else 0) for url in urls}
    order = best_first(urls, seen)
    return order, seen[order[0]][1]


def blamed(lines):
    """Hosts named by apt's errors about files."""
    return set(HOST.findall("\n".join(lines)))


def after(urls, hosts):
    """The servers of these hosts go last."""
    def bad(url):
        return url.split("/")[2] in hosts
    return [url for url in urls if not bad(url)] + [url for url in urls if bad(url)]


class Pace:
    """Notices a download that crawls: over a whole window it got less than
    a small part of what the best server gave when it was measured."""

    def __init__(self, best, window=60, share=0.08):
        self.floor, self.window, self.seen = best * share, window, []

    def crawls(self, have, now=None):
        now = time.monotonic() if now is None else now
        self.seen = [(at, size) for at, size in self.seen if now - at <= self.window * 1.5] + [(now, have)]
        at, size = self.seen[0]
        return bool(self.floor) and now - at >= self.window and (have - size) / (now - at) < self.floor
