# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for raye-windows-needs: what a program asks for that a space does
not have yet, read from the program itself. The programs here are small
PE files made by pe() below, with the imports and the .NET header a real
compiler would write.

    python3 -I -m unittest discover -s release/windows/tests
"""
import importlib.machinery
import importlib.util
import json
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
NEEDS = HERE.parent / "raye-windows-needs"


def load():
    loader = importlib.machinery.SourceFileLoader("raye_windows_needs", str(NEEDS))
    spec = importlib.util.spec_from_loader("raye_windows_needs", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def pe(imports=(), delayed=(), bits=32, clr=False):
    """A PE file with one section holding its import names, the way a
    linker lays them out: descriptors, then the DLL names."""
    sect_rva, sect_off, align = 0x1000, 0x200, 0x200
    body = bytearray()
    names = {}
    for dll in list(imports) + list(delayed):
        names[dll] = len(body)
        body += dll.encode() + b"\0"
    while len(body) % 4:
        body += b"\0"
    imp_at = len(body)
    for dll in imports:
        # OriginalFirstThunk, TimeDateStamp, ForwarderChain, Name, FirstThunk
        body += struct.pack("<5I", 0, 0, 0, sect_rva + names[dll], 0)
    body += b"\0" * 20
    delay_at = len(body)
    for dll in delayed:
        body += struct.pack("<8I", 1, sect_rva + names[dll], 0, 0, 0, 0, 0, 0)
    body += b"\0" * 32
    clr_at = len(body)
    if clr:
        body += struct.pack("<IHH", 72, 2, 5) + b"\0" * 64
    while len(body) % align:
        body += b"\0"

    dirs = [(0, 0)] * 16
    if imports:
        dirs[1] = (sect_rva + imp_at, 20 * (len(imports) + 1))
    if delayed:
        dirs[13] = (sect_rva + delay_at, 32 * (len(delayed) + 1))
    if clr:
        dirs[14] = (sect_rva + clr_at, 72)
    if bits == 64:
        opt = struct.pack("<HBBIIIII", 0x20b, 14, 0, len(body), 0, 0, 0x1000, 0x1000)
        opt += struct.pack("<QIIHHHHHHIIIIHHQQQQII", 0x140000000, 0x1000, align, 6, 0, 0, 0,
                           6, 0, 0, sect_rva + len(body), align, 0, 3, 0x8160,
                           0x100000, 0x1000, 0x100000, 0x1000, 0, 16)
    else:
        opt = struct.pack("<HBBIIIIII", 0x10b, 14, 0, len(body), 0, 0, 0x1000, 0x1000, 0)
        opt += struct.pack("<IIIHHHHHHIIIIHHIIIIII", 0x400000, 0x1000, align, 6, 0, 0, 0,
                           6, 0, 0, sect_rva + len(body), align, 0, 2, 0x8140,
                           0x100000, 0x1000, 0x100000, 0x1000, 0, 16)
    opt += b"".join(struct.pack("<II", *d) for d in dirs)
    machine = 0x8664 if bits == 64 else 0x14c
    head = struct.pack("<4sHHIIIHH", b"PE\0\0", machine, 1, 0, 0, 0, len(opt), 0x0102)
    section = struct.pack("<8sIIIIIIHHI", b".rdata", len(body), sect_rva, len(body), sect_off,
                          0, 0, 0, 0, 0x40000040)
    dos = bytearray(b"MZ" + b"\0" * 0x3e)
    dos[0x3c:0x40] = struct.pack("<I", 0x40)
    headers = bytes(dos) + head + opt + section
    return headers + b"\0" * (sect_off - len(headers)) + bytes(body)


class Reading(unittest.TestCase):
    """The PE reader on its own."""

    def setUp(self):
        self.mod = load()
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="needs-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, name, data):
        path = self.tmp / name
        path.write_bytes(data)
        return path

    def test_imports_of_a_32_bit_program(self):
        path = self.write("a.exe", pe(["KERNEL32.dll", "MSVBVM60.DLL"]))
        self.assertEqual(self.mod.read_pe(path).imports, {"kernel32.dll", "msvbvm60.dll"})

    def test_imports_of_a_64_bit_program(self):
        path = self.write("a.exe", pe(["mfc42u.dll", "user32.dll"], bits=64))
        info = self.mod.read_pe(path)
        self.assertEqual(info.imports, {"mfc42u.dll", "user32.dll"})
        self.assertEqual(info.bits, 64)

    def test_delay_loaded_dlls_count_too(self):
        path = self.write("a.exe", pe(["kernel32.dll"], delayed=["OpenAL32.dll"]))
        self.assertIn("openal32.dll", self.mod.read_pe(path).imports)

    def test_dotnet_header_is_seen(self):
        self.assertTrue(self.mod.read_pe(self.write("a.exe", pe(["mscoree.dll"], clr=True))).dotnet)
        self.assertFalse(self.mod.read_pe(self.write("b.exe", pe(["mscoree.dll"]))).dotnet)

    def test_not_a_program(self):
        self.assertIsNone(self.mod.read_pe(self.write("a.exe", b"hello")))
        self.assertIsNone(self.mod.read_pe(self.write("b.exe", b"MZ" + b"\xff" * 200)))
        self.assertIsNone(self.mod.read_pe(self.tmp / "missing.exe"))

    def test_broken_import_table_is_not_followed(self):
        data = bytearray(pe(["msvbvm60.dll"]))
        # point the import directory far past the end of the file
        at = 0x40 + 24 + 96 + 8
        data[at:at + 4] = struct.pack("<I", 0x7fff0000)
        self.assertEqual(self.mod.read_pe(self.write("a.exe", bytes(data))).imports, set())


class Needs(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="needs-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.app = self.tmp / "Program Files" / "Tool"
        self.app.mkdir(parents=True)
        self.space = self.tmp / "space"
        self.space.mkdir()

    def needs(self, exe, space=True):
        return self.mod.needs(exe, self.space if space else None)

    def exe(self, *imports, name="Tool.exe", **kw):
        path = self.app / name
        path.write_bytes(pe(imports, **kw))
        return path

    def test_visual_basic_6_program(self):
        self.assertEqual(self.needs(self.exe("msvbvm60.dll", "kernel32.dll")), ["vb6run"])

    def test_visual_basic_5_program(self):
        self.assertEqual(self.needs(self.exe("MSVBVM50.DLL")), ["vb5run"])

    def test_mfc_6_program(self):
        self.assertEqual(self.needs(self.exe("MFC42.DLL")), ["mfc42"])
        self.assertEqual(self.needs(self.exe("mfc42u.dll", name="U.exe")), ["mfc42"])

    def test_openal_game_that_ships_its_own_is_left_alone(self):
        exe = self.exe("OpenAL32.dll")
        self.assertEqual(self.needs(exe), ["openal"])
        (self.app / "openal32.DLL").write_bytes(b"MZ")
        self.assertEqual(self.needs(exe), [])

    def test_physx_loader(self):
        self.assertEqual(self.needs(self.exe("PhysXLoader.dll")), ["physx"])

    def test_a_dll_next_to_the_program_can_ask_too(self):
        exe = self.exe("kernel32.dll")
        (self.app / "audio.dll").write_bytes(pe(["openal32.dll"]))
        self.assertEqual(self.needs(exe), ["openal"])

    def test_what_the_layer_has_is_never_asked_for(self):
        exe = self.exe("d3dx9_43.dll", "xinput1_3.dll", "xaudio2_7.dll", "msvcp140.dll",
                       "msxml4.dll", "d3dcompiler_47.dll", "gdiplus.dll")
        self.assertEqual(self.needs(exe), [])

    def runtimeconfig(self, frameworks, name="Tool"):
        options = {"tfm": "net8.0-windows"}
        if len(frameworks) == 1:
            options["framework"] = frameworks[0]
        else:
            options["frameworks"] = frameworks
        (self.app / ("%s.runtimeconfig.json" % name)).write_text(json.dumps({"runtimeOptions": options}))

    def test_dotnet_desktop_program(self):
        exe = self.exe("kernel32.dll", bits=64)
        self.runtimeconfig([{"name": "Microsoft.NETCore.App", "version": "8.0.0"},
                            {"name": "Microsoft.WindowsDesktop.App", "version": "8.0.0"}])
        self.assertEqual(self.needs(exe), ["dotnetdesktop8"])

    def test_dotnet_10_and_11_desktop_programs(self):
        exe = self.exe("kernel32.dll", bits=64)
        for major in (10, 11):
            self.runtimeconfig([{"name": "Microsoft.NETCore.App", "version": "%d.0.0" % major},
                                {"name": "Microsoft.WindowsDesktop.App", "version": "%d.0.0" % major}])
            self.assertEqual(self.needs(exe), ["dotnetdesktop%d" % major])

    def test_dotnet_10_base_runtime_uses_the_desktop_verb(self):
        exe = self.exe("kernel32.dll", bits=64)
        self.runtimeconfig([{"name": "Microsoft.NETCore.App", "version": "10.0.0"}])
        self.assertEqual(self.needs(exe), ["dotnetdesktop10"])

    def test_dotnet_console_program(self):
        exe = self.exe("kernel32.dll", bits=64)
        self.runtimeconfig([{"name": "Microsoft.NETCore.App", "version": "6.0.0"}])
        self.assertEqual(self.needs(exe), ["dotnet6"])

    def test_older_and_newer_dotnet(self):
        exe = self.exe("kernel32.dll", bits=64)
        self.runtimeconfig([{"name": "Microsoft.WindowsDesktop.App", "version": "3.1.0"}])
        self.assertEqual(self.needs(exe), ["dotnetcoredesktop3"])
        self.runtimeconfig([{"name": "Microsoft.WindowsDesktop.App", "version": "42.0.0"}])
        self.assertEqual(self.needs(exe), [])

    def test_self_contained_dotnet_needs_nothing(self):
        exe = self.exe("kernel32.dll", bits=64)
        (self.app / "Tool.runtimeconfig.json").write_text(json.dumps(
            {"runtimeOptions": {"includedFrameworks": [
                {"name": "Microsoft.WindowsDesktop.App", "version": "8.0.11"}]}}))
        self.assertEqual(self.needs(exe), [])

    def packed(self, config, version=6, at=None, name="Tool.exe"):
        """A program published as one file, its runtimeconfig.json inside."""
        head = bytearray(pe(["kernel32.dll"], bits=64))
        marker = len(head)
        head += b"\0" * 8 + self.mod.PACKED_MARK
        text = json.dumps(config).encode()
        start = len(head)
        head += text
        bundle = len(head)
        head += struct.pack("<IIi", version, 0, 1) + b"\x0cABCDEFGHIJKL"
        head += struct.pack("<qqqqQ", 0, 0, start, len(text), 0)
        struct.pack_into("<q", head, marker, bundle if at is None else at)
        (self.app / name).write_bytes(bytes(head))
        return self.app / name

    def test_dotnet_program_published_as_one_file(self):
        exe = self.packed({"runtimeOptions": {"frameworks": [
            {"name": "Microsoft.NETCore.App", "version": "9.0.0"},
            {"name": "Microsoft.WindowsDesktop.App", "version": "9.0.0"}]}})
        self.assertEqual(self.needs(exe), ["dotnetdesktop9"])

    def test_one_file_that_brings_its_own_dotnet_needs_nothing(self):
        exe = self.packed({"runtimeOptions": {"includedFrameworks": [
            {"name": "Microsoft.WindowsDesktop.App", "version": "9.0.0"}]}})
        self.assertEqual(self.needs(exe), [])

    def test_broken_one_file_program_is_ignored(self):
        config = {"runtimeOptions": {"framework": {"name": "Microsoft.WindowsDesktop.App", "version": "9.0.0"}}}
        for at in (0, -5, 1 << 40):
            self.assertEqual(self.needs(self.packed(config, at=at)), [])
        self.assertEqual(self.needs(self.packed(config, version=1)), [])

    def desktop(self, version="8.0.0", bits=64):
        exe = self.exe("kernel32.dll", bits=bits)
        (self.app / "Tool.runtimeconfig.json").write_text(json.dumps({"runtimeOptions": {"framework": {
            "name": "Microsoft.WindowsDesktop.App", "version": version}}}))
        return exe

    def runtime(self, version, folder="Program Files", name="Microsoft.WindowsDesktop.App"):
        (self.space / "drive_c" / folder / "dotnet/shared" / name / version).mkdir(parents=True)

    def test_dotnet_the_person_installed_in_the_space_is_not_fetched_again(self):
        exe = self.desktop("8.0.4")
        self.runtime("8.0.11")
        self.assertEqual(self.needs(exe), [])

    def test_an_older_or_another_dotnet_does_not_do(self):
        exe = self.desktop("8.0.4")
        self.runtime("8.0.2")
        self.runtime("9.0.1")
        self.runtime("8.0.11", name="Microsoft.NETCore.App")
        self.assertEqual(self.needs(exe), ["dotnetdesktop8"])

    def test_a_32_bit_program_needs_the_32_bit_dotnet(self):
        exe = self.desktop(bits=32)
        self.runtime("8.0.11")
        self.assertEqual(self.needs(exe), ["dotnetdesktop8"])
        self.runtime("8.0.11", folder="Program Files (x86)")
        self.assertEqual(self.needs(exe), [])

    def test_a_program_with_the_webview2_loader_beside_it(self):
        exe = self.exe("kernel32.dll", bits=64)
        self.assertEqual(self.needs(exe), [])
        (self.app / "WebView2Loader.dll").write_bytes(b"MZ")
        self.assertEqual(self.needs(exe), ["webview2"])

    def test_a_dotnet_program_keeps_the_loader_in_runtimes(self):
        exe = self.exe("kernel32.dll", bits=64)
        loader = self.app / "runtimes/win-x64/native/WebView2Loader.dll"
        loader.parent.mkdir(parents=True)
        loader.write_bytes(b"MZ")
        self.assertEqual(self.needs(exe), ["webview2"])

    def test_a_program_with_the_loader_built_in(self):
        for text in (self.mod.WEBVIEW2_ID.encode(), self.mod.WEBVIEW2_ID.encode("utf-16-le")):
            exe = self.app / "Tool.exe"
            exe.write_bytes(pe(["kernel32.dll"], bits=64) + text)
            self.assertEqual(self.needs(exe), ["webview2"])

    def test_webview2_already_in_the_space(self):
        exe = self.exe("webview2loader.dll", bits=64)
        self.assertEqual(self.needs(exe), ["webview2"])
        edge = self.space / "drive_c/Program Files (x86)/Microsoft/EdgeWebView/Application/143.0.1.2"
        edge.mkdir(parents=True)
        self.assertEqual(self.needs(exe), ["webview2"])
        (edge / "msedgewebview2.exe").write_bytes(b"MZ")
        self.assertEqual(self.needs(exe), [])

    def test_a_program_that_brings_its_own_webview2(self):
        exe = self.exe("webview2loader.dll", bits=64)
        own = self.app / "Runtime/143.0.1.2"
        own.mkdir(parents=True)
        (own / "msedgewebview2.exe").write_bytes(b"MZ")
        self.assertEqual(self.needs(exe), [])

    def test_broken_runtimeconfig_is_ignored(self):
        exe = self.exe("kernel32.dll", bits=64)
        (self.app / "Tool.runtimeconfig.json").write_text("{not json")
        self.assertEqual(self.needs(exe), [])

    def test_what_the_space_has_is_not_asked_again(self):
        exe = self.exe("msvbvm60.dll", "mfc42.dll")
        (self.space / ".raye-components").write_text("vcrun2022 vb6run\n")
        self.assertEqual(self.needs(exe), ["mfc42"])
        (self.space / "winetricks.log").write_text("mfc42\n")
        self.assertEqual(self.needs(exe), [])

    def test_a_crowded_folder_is_read_up_to_a_limit(self):
        exe = self.exe("kernel32.dll")
        for i in range(self.mod.MAX_DLLS + 20):
            (self.app / ("p%03d.dll" % i)).write_bytes(b"MZ")
        self.assertEqual(self.needs(exe), [])

    def test_command_line(self):
        exe = self.exe("msvbvm60.dll", "openal32.dll")
        r = subprocess.run([sys.executable, "-I", str(NEEDS), str(exe), str(self.space)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout), (0, "openal vb6run\n"))
        r = subprocess.run([sys.executable, "-I", str(NEEDS), str(self.tmp / "nope.exe")],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout), (0, ""))


class Runtimes(unittest.TestCase):
    """Microsoft's own installers, known from their version details."""

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="needs-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def runtime(self, name, product="", company="Microsoft Corporation"):
        def text(key, value):
            return (key + "\0\0" + value + "\0").encode("utf-16-le")
        path = self.tmp / name
        path.write_bytes(pe(["kernel32.dll"]) + text("CompanyName", company) + text("ProductName", product))
        return subprocess.run([sys.executable, "-I", str(NEEDS), "--runtime", str(path)],
                              capture_output=True, text=True, check=True).stdout.strip()

    def test_dotnet(self):
        for name, product, told in (
                ("windowsdesktop-runtime-8.0.11-win-x64.exe", "Microsoft Windows Desktop Runtime - 8.0.11 (x64)", ".NET 8|yes"),
                ("windowsdesktop-runtime-8.0.11-win-x86 (1).exe", "", ".NET 8|yes"),
                ("renamed.exe", "Microsoft Windows Desktop Runtime - 9.0.1 (x64)", ".NET 9|yes"),
                ("dotnet-runtime-6.0.36-win-x64.exe", "", ".NET 6|yes"),
                # Raye has no 32-bit file for these, and nothing for ASP.NET
                ("windowsdesktop-runtime-10.0.1-win-x86.exe", "", ".NET 10|no"),
                ("windowsdesktop-runtime-8.0.11-win-arm64.exe", "", ".NET 8|no"),
                ("aspnetcore-runtime-8.0.11-win-x64.exe", "", ".NET 8|no")):
            with self.subTest(name):
                self.assertEqual(self.runtime(name, product), told)

    def test_webview2(self):
        for name in ("MicrosoftEdgeWebview2Setup.exe", "MicrosoftEdgeWebView2RuntimeInstallerX64.exe",
                     "MicrosoftEdgeWebview2Setup (2).exe"):
            self.assertIn(self.runtime(name), ("WebView2|yes", "WebView2|no"))

    def test_other_files_are_not_runtimes(self):
        self.assertEqual(self.runtime("windowsdesktop-runtime-8.0.11-win-x64.exe", company="Someone"), "")
        self.assertEqual(self.runtime("dotnet-sdk-8.0.400-win-x64.exe", "Microsoft .NET SDK 8.0.400 (x64)"), "")
        self.assertEqual(self.runtime("setup.exe", "Microsoft Edge"), "")


if __name__ == "__main__":
    unittest.main()
