#!/usr/bin/python3 -I
# SPDX-License-Identifier: GPL-3.0-or-later
"""unattended-upgrades looks through every known package once per line of its
Package-Blacklist: minutes of work each day. This joins the lines into one
in the packaged file; the source stays readable."""
import re
import sys

LIST = re.compile(r'(Unattended-Upgrade::Package-Blacklist \{\n)(.*?)(\n\};)', re.S)


def joined(text):
    m = LIST.search(text)
    names = re.findall(r'^\s*"(.*)";', m.group(2), re.M) if m else []
    if not names:
        raise SystemExit("one_held_list: no Package-Blacklist")
    # "(?:" also keeps apt from reading it as its own, slower kind of pattern
    return text[:m.end(1)] + '    "(?:%s)";' % "|".join(names) + text[m.start(3):]


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        new = joined(f.read())
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        f.write(new)
