#!/usr/bin/env python3
"""Choose the files: pick-firmware.py LINUX_FIRMWARE_GIT TAG UBUNTU_FIRMWARE_DIR

Writes firmware.manifest: what firmware.list names, upstream has at TAG
and the Ubuntu folder lacks. One line per file ("sha256  path") or per
link ("link  path  target")."""
import fnmatch
import hashlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True, stdout=subprocess.PIPE).stdout


def plain(name):
    return re.sub(r"\.(zst|xz)$", "", name)


def links(whence):
    """The Link: lines of WHENCE, as {path: target path from the top}."""
    found = {}
    for path, target in re.findall(r"^Link: *((?:\\ |\S)+) *-> *((?:\\ |\S)+)", whence, re.M):
        path, target = path.replace("\\ ", " "), target.replace("\\ ", " ")
        found[path] = os.path.normpath(os.path.join(os.path.dirname(path), target))
    return found


def choose(patterns, files, linked, present):
    """(files, links) to ship. A link's target always comes with it, so that
    the link works whatever Ubuntu ships."""
    def wanted(path):
        return path not in present and any(fnmatch.fnmatchcase(path, p) for p in patterns)
    keep = {p for p in files if wanted(p)}
    keep_links = {}
    for path in sorted(p for p in linked if wanted(p)):
        end, hops = linked[path], 0
        while end in linked and hops < 5:
            end, hops = linked[end], hops + 1
        if end not in files:
            continue
        keep_links[path] = end
        keep.add(end)
    return sorted(keep), keep_links


def main(repo, tag, ubuntu):
    with open(os.path.join(HERE, "firmware.list"), encoding="utf-8") as f:
        patterns = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    files = set(git(repo, "ls-tree", "-r", "-z", "--name-only", tag).decode().split("\0")) - {""}
    linked = links(git(repo, "show", f"{tag}:WHENCE").decode())
    present = {plain(os.path.relpath(os.path.join(d, n), ubuntu))
               for d, _, names in os.walk(ubuntu, followlinks=True) for n in names}
    keep, keep_links = choose(patterns, files, linked, present)
    git(repo, "checkout", tag, "--", *keep)
    with open(os.path.join(HERE, "firmware.manifest"), "w", encoding="utf-8") as out:
        out.write(f"commit  {git(repo, 'rev-parse', tag + '^{commit}').decode().strip()}  {tag}\n")
        for path in keep:
            with open(os.path.join(repo, path), "rb") as f:
                out.write(f"{hashlib.sha256(f.read()).hexdigest()}  {path}\n")
        for path, target in sorted(keep_links.items()):
            out.write(f"link  {path}  {target}\n")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
