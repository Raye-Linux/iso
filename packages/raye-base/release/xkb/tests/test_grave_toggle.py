# SPDX-License-Identifier: GPL-3.0-or-later
"""The raye:grave_toggle keyboard option, compiled by libxkbcommon."""
import ctypes
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SYSTEM = "/usr/share/X11/xkb"
TLDE = 49          # evdev code of the grave key (keycode 41 + 8)
NO_DEFAULT_INCLUDES = 1

xkb = ctypes.CDLL("libxkbcommon.so.0")
xkb.xkb_context_new.restype = ctypes.c_void_p
xkb.xkb_context_include_path_append.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
xkb.xkb_keymap_new_from_names.restype = ctypes.c_void_p
xkb.xkb_keymap_new_from_names.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
xkb.xkb_keymap_key_get_syms_by_level.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
    ctypes.POINTER(ctypes.POINTER(ctypes.c_uint32))]
xkb.xkb_keysym_get_name.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]


class Names(ctypes.Structure):
    _fields_ = [(n, ctypes.c_char_p) for n in ("rules", "model", "layout", "variant", "options")]


def keymap(options):
    ctx = xkb.xkb_context_new(NO_DEFAULT_INCLUDES)
    for path in (str(ROOT), SYSTEM):
        assert xkb.xkb_context_include_path_append(ctx, path.encode()) == 1, path
    names = Names(b"evdev", b"pc105", b"us,th", b"", options.encode())
    km = xkb.xkb_keymap_new_from_names(ctx, ctypes.byref(names), 0)
    assert km, "keymap did not compile"
    return km


def symbol(km, group, level=0):
    syms = ctypes.POINTER(ctypes.c_uint32)()
    n = xkb.xkb_keymap_key_get_syms_by_level(km, TLDE, group, level, ctypes.byref(syms))
    assert n == 1
    buf = ctypes.create_string_buffer(64)
    xkb.xkb_keysym_get_name(syms[0], buf, 64)
    return buf.value.decode()


class GraveToggle(unittest.TestCase):
    def test_the_second_layout_switches_back_on_grave(self):
        self.assertEqual(symbol(keymap("raye:grave_toggle"), 1), "ISO_Next_Group")

    def test_the_first_layout_switches_too(self):
        self.assertEqual(symbol(keymap("raye:grave_toggle"), 0), "ISO_Next_Group")

    def test_shift_still_types_what_is_on_the_key(self):
        km = keymap("raye:grave_toggle")
        self.assertEqual(symbol(km, 0, 1), "asciitilde")
        self.assertEqual(symbol(km, 1, 1), "percent")

    def test_without_the_option_nothing_changes(self):
        km = keymap("")
        self.assertEqual(symbol(km, 0), "grave")
        self.assertNotEqual(symbol(km, 1), "ISO_Next_Group")

    def test_system_options_still_work_next_to_it(self):
        self.assertEqual(symbol(keymap("grp:alt_shift_toggle,raye:grave_toggle"), 1), "ISO_Next_Group")


if __name__ == "__main__":
    unittest.main()
