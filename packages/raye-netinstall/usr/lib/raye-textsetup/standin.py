# SPDX-License-Identifier: GPL-3.0-or-later
"""The part of Calamares' "libcalamares" the install steps use, without Calamares.

The command line runs the very steps Raye Setup runs. They ask for shared
values, their settings, a progress bar, a log and commands in the new system;
here is all of it, in plain Python."""
import os
import subprocess
import sys
import types

ENVIRONMENT = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LC_ALL": "C", "DEBIAN_FRONTEND": "noninteractive"}


class Storage:
    def __init__(self, first=None):
        self._kept = dict(first or {})

    def value(self, key):
        return self._kept.get(key)

    def insert(self, key, value):
        self._kept[key] = value

    def remove(self, key):
        self._kept.pop(key, None)

    def contains(self, key):
        return key in self._kept

    def keys(self):
        return list(self._kept)

    def count(self):
        return len(self._kept)


def _hand_over(output, callback):
    if callback is None:
        return
    for line in output.splitlines(keepends=True):
        callback.append(line) if isinstance(callback, list) else callback(line)


def build(storage, log, bar):
    """A module to stand under the name "libcalamares"."""
    lib = types.ModuleType("libcalamares")
    lib.ORGANIZATION_NAME, lib.APPLICATION_NAME, lib.VERSION, lib.VERSION_SHORT = "Raye", "Raye Setup", "text", "text"
    lib.globalstorage = storage
    lib.job = types.SimpleNamespace(configuration={}, working_path="", pretty_name="", setprogress=bar)

    def spawn(argv, stdin="", timeout=0):
        argv = argv.split() if isinstance(argv, str) else [str(a) for a in argv]
        log("run: " + " ".join(argv))
        try:
            done = subprocess.run(argv, input=stdin or "", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  errors="replace", timeout=timeout or None, env=ENVIRONMENT)
        except FileNotFoundError:
            return -1, "not found"
        except subprocess.TimeoutExpired:
            return -4, "took too long"
        if done.returncode:
            log(f"exit {done.returncode}: {done.stdout[-4000:]}")
        return done.returncode, done.stdout

    def inside(argv):
        root = storage.value("rootMountPoint")
        if not root or root == "/":
            raise RuntimeError("the new system is not mounted")
        return ["chroot", root, *(argv.split() if isinstance(argv, str) else [str(a) for a in argv])]

    def target_env_call(argv, stdin="", timeout=0):
        return spawn(inside(argv), stdin, timeout)[0]

    def check_target_env_call(argv, stdin="", timeout=0):
        code, said = spawn(inside(argv), stdin, timeout)
        if code:
            raise subprocess.CalledProcessError(code, argv, said)
        return 0

    def check_target_env_output(argv, stdin="", timeout=0):
        code, said = spawn(inside(argv), stdin, timeout)
        if code:
            raise subprocess.CalledProcessError(code, argv, said)
        return said

    def process(argv, callback, stdin, timeout):
        code, said = spawn(argv, stdin, timeout)
        _hand_over(said, callback)
        if code:
            raise subprocess.CalledProcessError(code, argv, said)
        return 0

    def mount(device, where, filesystem="", options=""):
        os.makedirs(where, exist_ok=True)
        argv = ["mount"]
        if filesystem:
            argv += ["-t", filesystem]
        if options:
            argv += ["-o", options]
        return spawn([*argv, device, where])[0]

    lib.utils = types.SimpleNamespace(
        debug=log, warning=lambda text: log(f"warning: {text}"), error=lambda text: log(f"error: {text}"),
        target_env_call=target_env_call, check_target_env_call=check_target_env_call,
        check_target_env_output=check_target_env_output,
        target_env_process_output=lambda a, callback=None, stdin="", timeout=0: process(inside(a), callback, stdin, timeout),
        host_env_process_output=lambda a, callback=None, stdin="", timeout=0: process(a, callback, stdin, timeout),
        mount=mount, gettext_path=lambda: None, gettext_languages=lambda: [], obscure=lambda text: text)
    return lib


def install(lib):
    sys.modules["libcalamares"] = lib
    # some steps say "from libcalamares.utils import ..."
    utils = types.ModuleType("libcalamares.utils")
    vars(utils).update(vars(lib.utils))
    sys.modules["libcalamares.utils"] = utils
