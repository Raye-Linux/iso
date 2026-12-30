from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
PAM = HERE.parent / "sddm"
PATHS = HERE.parents[2] / "debian" / "raye-release-paths"


def test_sddm_passes_the_wallet_password_to_plasma_6():
    text = PAM.read_text()
    assert re.search(r"(?m)^-auth\s+optional\s+pam_kwallet5\.so\s*$", text)
    assert re.search(
        r"(?m)^-session\s+optional\s+pam_kwallet5\.so auto_start "
        r"kwalletd=/usr/bin/ksecretd\s*$", text
    )


def test_raye_installs_the_sddm_config_as_a_diversion():
    text = PATHS.read_text()
    assert re.search(
        r"(?m)^raye-desktop\s+release/pam/sddm\s+etc/pam\.d/sddm\s+divert\s*$",
        text,
    )
