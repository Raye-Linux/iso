"""The Start entries Raye replaces.

A stock app the user must not meet (a wallet manager, a package tool) stays
installed and runnable and leaves Start and its search. A stock app the user
does need keeps its command under a plain name, in English and French.
"""

import configparser
import pathlib
import re
import unittest

IDENTITY = pathlib.Path(__file__).resolve().parent.parent
APPS = IDENTITY / "apps"
PATHS = IDENTITY.parent.parent / "debian" / "raye-release-paths"

HIDDEN = {
    "org.kde.kdeconnect.sms.desktop": "kdeconnect-sms",
    "org.kde.kmenuedit.desktop": "kmenuedit",
    "org.kde.kwalletmanager.desktop": "kwalletmanager5 %F",
    "winetricks.desktop": "winetricks --gui",
    # Settings > Recovery covers it; kept for support from a terminal
    "btrfs-assistant.desktop": "btrfs-assistant-launcher",
    # Raye Synth needs no window; Qsynth's own fails on JACK
    "org.rncbc.qsynth.desktop": "qsynth",
    # KDE's key manager: its assistant popped up over the desktop
    "org.kde.kgpg.desktop": "kgpg %U",
}
RENAMED = {
    "org.kde.kdeconnect.app.desktop": ("Your Phone", "Votre téléphone", "kdeconnect-app"),
    "org.kde.partitionmanager.desktop": ("Disk Management", "Gestion des disques", "partitionmanager"),
}
LANGUAGES = ("de", "es", "fr", "hu", "it", "pt_BR", "ru", "uk")
BRANDS = re.compile(r"kde|plasma|wine|kwallet|synaptic", re.I)
SHOWN_KEYS = re.compile(r"^(name|genericname|comment)(\[.*\])?$")


def entry(name):
    parser = configparser.RawConfigParser(strict=True, interpolation=None)
    parser.optionxform = str
    parser.read(APPS / name, encoding="utf-8")
    return parser["Desktop Entry"]


class Entries(unittest.TestCase):
    def test_synaptic_is_not_put_aside(self):
        # Beta 2: the image has no Synaptic; one a person installs shows
        self.assertFalse((APPS / "synaptic.desktop").exists())

    def test_kgpg_autostart_is_not_diverted(self):
        # a conffile diverted before its package is installed reads as
        # "deleted by you": installing KGpg then stops at a dpkg question.
        # Its own autostart only runs when KGpg is told to (kgpgrc).
        self.assertFalse((IDENTITY.parent / "xdg" / "autostart" / "org.kde.kgpg.desktop").exists())
        self.assertNotIn("autostart/org.kde.kgpg.desktop", PATHS.read_text(encoding="utf-8"))

    def test_screen_recordings_default_to_h264(self):
        # Spectacle's own default is WebM/VP9, which nearly every PC encodes on
        # the processor, slowly: a long recording then stays on "Spectacle is
        # Finishing the Recording" for hours (reported 2026-12-10). H.264 goes
        # to the graphics card when it can, x264 otherwise. Not locked: a
        # person who picks WebM keeps it. 2 is VideoPlatform::MP4_H264.
        rc = IDENTITY.parent / "xdg" / "spectaclerc"
        text = rc.read_text(encoding="utf-8")
        self.assertIn("[VideoSave]", text)
        self.assertIn("preferredVideoFormat=2", text.splitlines())
        self.assertNotIn("[$i]", text)

    def test_a_screenshot_is_copied_and_a_region_ends_with_the_drag(self):
        rc = configparser.ConfigParser()
        rc.read(IDENTITY.parent / "xdg" / "spectaclerc")
        self.assertEqual(rc["General"]["clipboardGroup"], "PostScreenshotCopyImage")
        self.assertEqual(rc["General"]["useReleaseToCapture"], "true")

    def test_kgpg_never_asks_or_starts_by_itself(self):
        # the owner's photo after Beta 2: the KGpg Assistant open over the
        # desktop. The assistant shows at KGpg's first start (and again at
        # every start until it is finished, a restored session included),
        # and it offers to start KGpg at each sign-in. Raye's defaults,
        # locked ([$i]) so a kgpgrc of the person's cannot turn them back:
        # no assistant, no start at sign-in, and the GnuPG config file set
        # so KGpg does not ask for it either. KGpg still opens by hand.
        rc = IDENTITY.parent / "xdg" / "kgpgrc"
        groups, group = {}, None
        for line in rc.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("["):
                group = groups.setdefault(line.strip("[]"), {})
                continue
            key, _, value = line.partition("=")
            group[key] = value
        self.assertEqual(groups["General Options"]["First run[$i]"], "false")
        self.assertEqual(groups["User Interface"]["AutoStart[$i]"], "false")
        self.assertEqual(groups["GPG Settings"]["gpg_config_path[$e]"], "$HOME/.gnupg/gpg.conf")
        paths = PATHS.read_text(encoding="utf-8")
        self.assertIn("raye-desktop  release/xdg                     etc/xdg", paths)

    def test_nothing_else_is_in_the_folder(self):
        self.assertEqual({p.name for p in APPS.iterdir()}, set(HIDDEN) | set(RENAMED))

    def test_hidden_entries_are_hidden_and_still_run(self):
        for name, command in HIDDEN.items():
            with self.subTest(name):
                self.assertEqual(entry(name)["NoDisplay"], "true")
                self.assertEqual(entry(name)["Exec"], command)

    def test_renamed_entries_show_and_keep_their_command(self):
        for name, (english, french, command) in RENAMED.items():
            with self.subTest(name):
                e = entry(name)
                self.assertEqual(e["Name"], english)
                self.assertEqual(e["Name[fr]"], french)
                self.assertEqual(e["Exec"], command)
                self.assertNotIn("NoDisplay", e)
                self.assertIn("Comment", e)
                self.assertIn("Comment[fr]", e)

    def test_renamed_entries_can_still_be_found_by_their_old_word(self):
        self.assertIn("kdeconnect", entry("org.kde.kdeconnect.app.desktop")["Keywords"])
        self.assertIn("partition", entry("org.kde.partitionmanager.desktop")["Keywords"])

    def test_no_shown_text_names_the_parts_underneath(self):
        for name in RENAMED:
            for key, value in entry(name).items():
                if SHOWN_KEYS.match(key):
                    self.assertIsNone(BRANDS.search(value), f"{name} {key}={value}")

    def test_only_raye_languages(self):
        for path in APPS.iterdir():
            for key in entry(path.name):
                lang = re.search(r"\[(.*)\]", key)
                if lang:
                    self.assertIn(lang.group(1), LANGUAGES, f"{path.name} {key}")


class Shipped(unittest.TestCase):
    def test_spice_console_defaults(self):
        control = PATHS.with_name("control").read_text()
        desktop = control.split("Package: raye-desktop\n", 1)[1].split("\n\n", 1)[0]
        depends = desktop.split("\nDepends:", 1)[1].split("\nDescription:", 1)[0]
        packages = {item.strip() for item in depends.split(",")}
        for package in ("virt-viewer", "gstreamer1.0-plugins-base",
                        "gstreamer1.0-plugins-good", "gstreamer1.0-libav"):
            self.assertIn(package, packages)

        defaults = configparser.ConfigParser()
        defaults.read(IDENTITY.parent / "xdg" / "kde-mimeapps.list")
        for mime in ("application/x-virt-viewer", "x-scheme-handler/spice"):
            self.assertEqual(defaults["Default Applications"][mime], "remote-viewer.desktop")

    def test_every_entry_takes_the_place_of_the_stock_file(self):
        self.assertRegex(
            PATHS.read_text(),
            r"(?m)^raye-desktop\s+release/identity/apps/\*\.desktop\s+usr/share/applications\s+divert\s*$",
        )


if __name__ == "__main__":
    unittest.main()
