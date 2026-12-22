# SPDX-License-Identifier: GPL-3.0-or-later
"""The install steps in Raye Setup's own order, read from its settings.

The net install changes two things: the image copy becomes the download, and
the placeholder start file goes (it is there for an image that carries none
for the kernel it was started with; here the packages make their own)."""
import importlib.util
import os
import sys

import yaml

import builtin

FETCHED = {"rayecopy": "rayefetch", "unpackfs": "rayefetch"}
DROPPED = ("shellprocess@raye_initrd",)
# steps that set up a desktop which is not there
DESKTOP_ONLY = ("displaymanager", "rayedesktop", "shellprocess@raye_drivers")
# takes Setup's own programs off the new disk, where the normal install
# removes the live packages
END = "rayefetch@raye_net_end"
SETTINGS = "/etc/calamares"
FOLDERS = ("/usr/lib/calamares/modules", "/usr/lib/x86_64-linux-gnu/calamares/modules")


def for_net(steps):
    made = [FETCHED.get(step, step) for step in steps if step not in DROPPED + (END,)]
    if not made:
        return made
    at = made.index("packages") if "packages" in made else len(made) - (made[-1] == "umount")
    return made[:at] + [END] + made[at:]


def _load(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def read(settings=SETTINGS):
    """(steps, {name@id: its settings file})"""
    whole = _load(os.path.join(settings, "settings.conf"))
    steps = [step for part in whole["sequence"] for step in part.get("exec", [])]
    files = {f"{i['module']}@{i['id']}": i["config"] for i in whole.get("instances", [])}
    return steps, files


def rewrite(settings=SETTINGS):
    """Changes the settings Raye Setup's window reads, for this start only."""
    path = os.path.join(settings, "settings.conf")
    whole = _load(path)
    for part in whole["sequence"]:
        if "exec" in part:
            part["exec"] = for_net(part["exec"])
    if not any("rayefetch" in part.get("exec", []) for part in whole["sequence"]):
        raise ValueError("this Setup has no copy step to replace")
    name, tag = END.split("@")
    whole["instances"] = [i for i in whole.get("instances", []) if i["id"] != tag] + [
        {"id": tag, "module": name, "config": tag + ".conf"}]
    for to, what in ((path, whole), (os.path.join(settings, "modules", tag + ".conf"), {"end": True})):
        with open(to, "w", encoding="utf-8") as f:
            yaml.safe_dump(what, f, sort_keys=False)
    keep_nothing_to_remove(settings)


def keep_nothing_to_remove(settings=SETTINGS):
    """The live packages were never put on the disk, and apt fails for a name
    it doesn't know: only the languages are left in that step."""
    path = os.path.join(settings, "modules", "packages.conf")
    if not os.path.exists(path):
        return
    step = _load(path)
    step["operations"] = [{key: names for key, names in part.items() if key != "remove"}
                          for part in step.get("operations", []) if set(part) != {"remove"}]
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(step, f, sort_keys=False)


def settings_of(step, files, settings=SETTINGS):
    name = files.get(step, step.split("@")[0] + ".conf")
    path = os.path.join(settings, "modules", name)
    return _load(path) if os.path.exists(path) else {}


def folder_of(module, folders=FOLDERS):
    for top in folders:
        path = os.path.join(top, module)
        if os.path.exists(os.path.join(path, "main.py")):
            return path
    raise FileNotFoundError(f"no install step called {module}")


def run_step(step, lib, files, settings=SETTINGS, folders=FOLDERS):
    """None, or (title, text) as the step itself gives it."""
    module = step.split("@")[0]
    lib.job.configuration = settings_of(step, files, settings)
    if module in builtin.STEPS:
        return builtin.STEPS[module](lib, lib.job.configuration)
    lib.job.working_path = folder_of(module, folders)
    spec = importlib.util.spec_from_file_location("raye_step_" + module, os.path.join(lib.job.working_path, "main.py"))
    loaded = importlib.util.module_from_spec(spec)
    kept = list(sys.path)
    try:
        spec.loader.exec_module(loaded)
        return loaded.run()
    finally:
        sys.path[:] = kept


def missing(steps, folders=FOLDERS):
    """Steps nothing here can run: found before the disk is touched."""
    lost = []
    for step in steps:
        module = step.split("@")[0]
        if module not in builtin.STEPS:
            try:
                folder_of(module, folders)
            except FileNotFoundError:
                lost.append(step)
    return lost
