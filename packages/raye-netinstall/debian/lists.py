#!/usr/bin/env python3
"""lists.py ISO_TREE OUT: full.list and locales, read from the normal ISO's
build, so both install the same packages."""
import pathlib
import re
import sys

KERNEL = "linux-generic-hwe-26.04"


def full(live_list, live_only, brought=""):
    names = [line.split("#")[0].strip() for line in (live_list + "\n" + brought).splitlines()]
    names = [name for name in dict.fromkeys(names) if name and name not in live_only]
    # build.sh adds the kernel by itself while its list doesn't name one
    return names if any(name.startswith("linux-") for name in names) else [*names, KERNEL]


def locales(build):
    found = re.search(r"in_root locale-gen (.*?) >/dev/null", build)
    if not found or len(found[1].split()) < 7:
        raise SystemExit("lists.py: no locales in build.sh")
    return found[1]


def main(tree, out):
    tree, out = pathlib.Path(tree), pathlib.Path(out)
    live_only = (out / "live-only.list").read_text().split()
    names = full((tree / "config/live.list").read_text(), live_only,
                 (pathlib.Path(__file__).parent / "brought.list").read_text())
    if "raye-desktop" not in names:
        raise SystemExit("lists.py: config/live.list has no raye-desktop")
    (out / "full.list").write_text("\n".join(names) + "\n")
    (out / "locales").write_text(locales((tree / "build.sh").read_text()) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:3])
