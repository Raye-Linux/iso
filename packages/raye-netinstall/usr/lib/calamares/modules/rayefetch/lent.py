# SPDX-License-Identifier: GPL-3.0-or-later
"""Setup's own programs that its steps start inside the new system. A normal
install copies them with the live system and removes them with its packages;
here they are put there for these steps and taken away after them."""
import glob
import os
import re
import shutil

import yaml

SETTINGS = "/etc/calamares/modules/shellprocess*.conf"
KEPT = "/run/raye-setup/lent"
PROGRAM = re.compile(r"/usr/libexec/[A-Za-z0-9._-]+")


def programs(settings=SETTINGS):
    """What the steps that run in the new system call."""
    found = []
    for path in sorted(glob.glob(settings)):
        with open(path, encoding="utf-8") as f:
            step = yaml.safe_load(f) or {}
        if step.get("dontChroot"):
            continue
        script = step.get("script") or []
        for line in script if isinstance(script, list) else [script]:
            found += PROGRAM.findall(line["command"] if isinstance(line, dict) else str(line))
    return list(dict.fromkeys(found))


def nowhere(root, names, live="/"):
    """Programs that neither system has: their step would fail."""
    return [name for name in names
            if not any(os.path.isfile(os.path.join(top, name.lstrip("/"))) for top in (live, root))]


def lend(root, names, live="/", kept=KEPT):
    lent = []
    for name in names:
        source, target = os.path.join(live, name.lstrip("/")), os.path.join(root, name.lstrip("/"))
        if os.path.isfile(source) and not os.path.lexists(target):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(source, target)
            lent.append(name)
    os.makedirs(os.path.dirname(kept), exist_ok=True)
    with open(kept, "w", encoding="utf-8") as f:
        f.writelines(name + "\n" for name in lent)
    return lent


def take_back(root, kept=KEPT):
    try:
        with open(kept, encoding="utf-8") as f:
            names = f.read().split()
    except FileNotFoundError:
        return
    for name in names:
        try:
            os.unlink(os.path.join(root, name.lstrip("/")))
        except FileNotFoundError:
            pass
