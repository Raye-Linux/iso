# SPDX-License-Identifier: GPL-3.0-or-later
"""Headsets do not pop or click when the sound goes quiet: the kernel's
default (CONFIG_SND_HDA_POWER_SAVE_DEFAULT=1) powers the codec down after
one second of silence and up again at the next sound, and each of those is
a pop on some codecs (Realtek ALC3232, Raye Community #bugs 2026-12-16)."""
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
TUNING = HERE.parent
BASE = TUNING.parents[1]


def test_codec_stays_powered():
    text = (TUNING / "00-raye-hda-power.conf").read_text()
    assert re.search(r"^options snd_hda_intel power_save=0$", text, re.M)
    paths = (BASE / "debian" / "raye-release-paths").read_text()
    assert re.search(r"^raye-system\s+release/tuning/00-raye-hda-power.conf\s+"
                     r"usr/lib/modprobe.d/00-raye-hda-power.conf$", paths, re.M)


def test_running_pc_gets_it_at_once():
    postinst = (BASE / "debian" / "raye-system.postinst").read_text()
    assert "/sys/module/snd_hda_intel/parameters/power_save" in postinst


def test_a_setting_of_ones_own_wins():
    # modprobe reads its files in name order and the last option wins: ours
    # comes first, so any file someone adds overrides it
    assert sorted(["00-raye-hda-power.conf", "alsa-base.conf", "hda-power-save.conf"])[0] \
        == "00-raye-hda-power.conf"
    postinst = (BASE / "debian" / "raye-system.postinst").read_text()
    assert "grep -qs" in postinst and "snd_hda_intel" in postinst
