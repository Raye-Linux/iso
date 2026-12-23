# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the work area Raye publishes to X11 programs on Wayland.

KWin does not set _NET_WORKAREA on Xwayland's root, so Wine took the
whole screen for the work area: FL Studio's maximize covered the taskbar,
Wine asked KWin for fullscreen, and (with the fullscreen-off window rule)
waited for an answer that never came, so the window could not be moved
after a restore until something else got the focus. A KWin script sends
KWin's own work area to raye-xwayland-workarea, which writes it on the
root as _GTK_WORKAREAS_D<n>, the property Wine and GTK read first.

    python3 -I -m unittest discover -s release/windows/tests
"""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
WINDOWS = HERE.parent
BASE = WINDOWS.parent.parent
HELPER = WINDOWS / "workarea" / "raye-xwayland-workarea"
SCRIPT = WINDOWS / "workarea" / "kwin-script"
SERVICE = WINDOWS / "workarea" / "org.raye.XWaylandWorkArea.service"
NAME = "org.raye.XWaylandWorkArea"


def load():
    loader = importlib.machinery.SourceFileLoader("raye_xwayland_workarea", str(HELPER))
    spec = importlib.util.spec_from_loader("raye_xwayland_workarea", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def request(size=(1280, 800), desktops=(((0, 48, 1280, 704),),)):
    return json.dumps({"size": list(size), "desktops": [[list(a) for a in d] for d in desktops]})


class Areas(unittest.TestCase):
    def setUp(self):
        self.mod = load()

    def test_one_screen_with_panels(self):
        self.assertEqual(self.mod.areas(request(), (1280, 800)),
                         [[(0, 48, 1280, 704)]])

    def test_every_screen_and_every_desktop(self):
        two = ((0, 48, 1920, 984), (1920, 0, 2560, 1440))
        got = self.mod.areas(request((4480, 1440), (two, two)), (4480, 1440))
        self.assertEqual(got, [list(two), list(two)])

    def test_xwayland_scaled_by_the_session(self):
        # Xwayland set to draw at 2x: its root is twice KWin's logical size
        self.assertEqual(self.mod.areas(request(), (2560, 1600)),
                         [[(0, 96, 2560, 1408)]])

    def test_fractional_values_are_rounded(self):
        req = request((1280, 800), (((0, 47.6, 1280, 704.4),),))
        self.assertEqual(self.mod.areas(req, (1280, 800)), [[(0, 48, 1280, 704)]])

    def test_garbage_is_refused(self):
        for bad in ("", "nope", "[]", json.dumps({"size": [0, 0], "desktops": [[[0, 0, 1, 1]]]}),
                    json.dumps({"size": [1280, 800], "desktops": []}),
                    json.dumps({"size": [1280, 800], "desktops": [[[0, 0, -5, 10]]]}),
                    json.dumps({"size": [1280, 800], "desktops": [[["a", 0, 1, 1]]]}),
                    json.dumps({"size": [1280, 800], "desktops": [[[0, 0, 1, 1]]] * 65}),
                    json.dumps({"size": [1280, 800], "desktops": [[[0, 0, 1, 1]] * 33]})):
            with self.subTest(bad=bad[:40]):
                with self.assertRaises(ValueError):
                    self.mod.areas(bad, (1280, 800))


class Apply(unittest.TestCase):
    """The helper writes the root properties with xprop; a stand-in xprop
    records what it is asked and plays an Xwayland root of 1280x800."""

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.log = self.tmp / "xprop.log"
        fake = self.tmp / "bin"
        fake.mkdir()
        (fake / "xprop").write_text(
            "#!/bin/sh\n"
            'echo "$*" >> "%s"\n'
            'case "$*" in *-set*) exit 0 ;; esac\n'
            'case "$*" in *_GTK_WORKAREAS_D0*) [ -f "%s/have" ] && cat "%s/have" || echo "_GTK_WORKAREAS_D0:  not found." ;; esac\n'
            % (self.log, self.tmp, self.tmp))
        (fake / "xwininfo").write_text(
            "#!/bin/sh\necho '  Width: 1280'\necho '  Height: 800'\n")
        # Xwayland is running unless a test says it is not
        (fake / "pgrep").write_text('#!/bin/sh\n[ ! -e "%s/no-x" ]\n' % self.tmp)
        for f in fake.iterdir():
            f.chmod(0o755)
        self.env = dict(os.environ, PATH="%s:%s" % (fake, os.environ["PATH"]),
                        XDG_SESSION_TYPE="wayland", DISPLAY=":0",
                        XDG_RUNTIME_DIR=str(self.tmp))

    def run_helper(self, *args, env=None):
        return subprocess.run([sys.executable, "-I", str(HELPER), *args], env=env or self.env,
                              capture_output=True, text=True, timeout=30)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_sets_the_gtk_work_area_wine_reads(self):
        r = self.run_helper("--set", request())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-root -f _GTK_WORKAREAS_D0 32c -set _GTK_WORKAREAS_D0 0, 48, 1280, 704",
                      self.calls())

    def test_one_property_per_desktop(self):
        d = ((0, 48, 1280, 704),)
        r = self.run_helper("--set", request(desktops=(d, d, d)))
        self.assertEqual(r.returncode, 0, r.stderr)
        sets = [c for c in self.calls() if "-set" in c]
        self.assertEqual([c.split()[2] for c in sets],
                         ["_GTK_WORKAREAS_D0", "_GTK_WORKAREAS_D1", "_GTK_WORKAREAS_D2"])

    def test_nothing_written_when_the_root_already_says_it(self):
        (self.tmp / "have").write_text("_GTK_WORKAREAS_D0(CARDINAL) = 0, 48, 1280, 704\n")
        r = self.run_helper("--set", request())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse([c for c in self.calls() if "-set" in c])

    def test_never_on_an_x11_session(self):
        # there KWin itself sets _NET_WORKAREA and GTK's own property
        r = self.run_helper("--set", request(), env=dict(self.env, XDG_SESSION_TYPE="x11"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), [])

    def test_bad_request_writes_nothing(self):
        r = self.run_helper("--set", "{")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_x11_is_not_started_to_write_the_work_area(self):
        # any connection to the display starts Xwayland, xwininfo's included
        (self.tmp / "no-x").write_text("")
        r = self.run_helper("--set", request())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), [])

    def test_the_work_area_is_written_when_x11_starts(self):
        (self.tmp / "no-x").write_text("")
        self.run_helper("--set", request())
        (self.tmp / "no-x").unlink()
        r = self.run_helper("--apply-saved")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-root -f _GTK_WORKAREAS_D0 32c -set _GTK_WORKAREAS_D0 0, 48, 1280, 704",
                      self.calls())

    def test_applying_the_saved_area_does_not_write_it_back(self):
        # a newer area may arrive between the read and a write
        (self.tmp / "no-x").write_text("")
        self.run_helper("--set", request())
        (self.tmp / "no-x").unlink()
        saved = next(self.tmp.rglob("raye-xwayland-workarea.json"))
        before = saved.stat().st_ino
        self.run_helper("--apply-saved")
        self.assertEqual(saved.stat().st_ino, before)

    def test_the_first_windows_program_finds_the_area_in_place(self):
        # its launcher asks before Wine connects: this call may start X11
        (self.tmp / "no-x").write_text("")
        self.run_helper("--set", request())
        r = self.run_helper("--apply-saved")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-root -f _GTK_WORKAREAS_D0 32c -set _GTK_WORKAREAS_D0 0, 48, 1280, 704",
                      self.calls())

    def test_nothing_saved_is_not_an_error(self):
        r = self.run_helper("--apply-saved")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), [])


class XwaylandStart(unittest.TestCase):
    def test_the_x11_start_hook_applies_the_saved_work_area(self):
        hook = (BASE / "release/xdg/Xwayland-session.d/50-raye-x11-helpers").read_text()
        self.assertIn("/usr/libexec/raye-xwayland-workarea --apply-saved", hook)


class KWinScript(unittest.TestCase):
    def test_enabled_by_default(self):
        meta = json.loads((SCRIPT / "metadata.json").read_text())
        self.assertTrue(meta["KPlugin"]["EnabledByDefault"])
        self.assertEqual(meta["KPackageStructure"], "KWin/Script")
        self.assertEqual(meta["X-Plasma-API"], "javascript")
        self.assertTrue((SCRIPT / "contents" / meta["X-Plasma-MainScript"]).is_file())

    def test_sends_kwin_work_area_to_the_helper(self):
        js = (SCRIPT / "contents/code/main.js").read_text()
        self.assertIn("KWin.MaximizeArea", js)
        self.assertIn('"%s"' % NAME, js)
        self.assertIn('"/org/raye/XWaylandWorkArea"', js)
        self.assertIn('"Set"', js)
        for signal in ("screensChanged", "virtualScreenSizeChanged", "desktopsChanged",
                       "windowAdded", "windowRemoved", "frameGeometryChanged"):
            self.assertIn(signal, js)

    def test_a_new_window_does_not_wake_the_helper_for_nothing(self):
        js = (SCRIPT / "contents/code/main.js").read_text()
        added = js.split("workspace.windowAdded.connect(", 1)[1].split("});", 1)[0]
        self.assertIn("publish()", added)
        self.assertNotIn("publish(true)", js)

    def test_helper_answers_the_name_the_script_calls(self):
        svc = SERVICE.read_text()
        self.assertIn("Name=%s" % NAME, svc)
        self.assertIn("Exec=/usr/libexec/raye-xwayland-workarea", svc)
        self.assertIn(NAME, HELPER.read_text())


class Shipped(unittest.TestCase):
    def test_paths(self):
        lines = [l.split() for l in (BASE / "debian/raye-release-paths").read_text().splitlines()
                 if l.strip() and not l.startswith("#")]
        got = {l[1]: (l[0], l[2]) for l in lines}
        want = {
            "release/windows/workarea/raye-xwayland-workarea":
                ("raye-windows-apps", "usr/libexec/raye-xwayland-workarea"),
            "release/windows/workarea/org.raye.XWaylandWorkArea.service":
                ("raye-windows-apps", "usr/share/dbus-1/services/org.raye.XWaylandWorkArea.service"),
            "release/windows/workarea/kwin-script":
                ("raye-windows-apps", "usr/share/kwin/scripts/raye-xwayland-workarea"),
        }
        for src, dst in want.items():
            self.assertEqual(got.get(src), dst, src)

    def test_xprop_and_the_dbus_bindings_are_there(self):
        control = (BASE / "debian/control").read_text()
        block = control.split("Package: raye-windows-apps", 1)[1].split("\nPackage:", 1)[0]
        for dep in ("x11-utils", "python3-gi"):
            self.assertRegex(block, r"\b%s\b" % re.escape(dep))


if __name__ == "__main__":
    unittest.main()
