# SPDX-License-Identifier: GPL-3.0-or-later
"""The command line runs Raye Setup's steps: same order, same settings."""
import os
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(REPO / "usr/lib/raye-textsetup"))
yaml = pytest.importorskip("yaml")
import builtin  # noqa: E402
import sequence  # noqa: E402
import standin  # noqa: E402



USERS = {"defaultGroups": ["adm", "lpadmin", "sudo"], "sudoersGroup": "sudo", "user": {"shell": "/bin/bash"},
         "hostname": {"location": "EtcFile", "writeHostsFile": True}}


@pytest.fixture
def settings(tmp_path):
    """Two Setups: the released one copies with Calamares' own step."""
    def write(copy="unpackfs"):
        (tmp_path / "modules").mkdir(exist_ok=True)
        (tmp_path / "modules/shellprocess_a.conf").write_text("script: [a]\n")
        (tmp_path / "settings.conf").write_text(yaml.safe_dump({
            "instances": [{"id": "raye_initrd", "module": "shellprocess", "config": "x.conf"},
                          {"id": "a", "module": "shellprocess", "config": "shellprocess_a.conf"}],
            "sequence": [{"show": ["welcomeq"]}, {"exec": ["rayedisk", "mount", copy, "machineid",
                          "shellprocess@raye_initrd", "shellprocess@a", "umount"]}, {"show": ["finishedq"]}]}))
        return str(tmp_path)
    return write


@pytest.fixture
def lib(tmp_path):
    made = standin.build(standin.Storage({"rootMountPoint": str(tmp_path)}), lambda text: None, lambda share: None)
    calls = []
    made.calls, made.codes = calls, {}

    def call(argv, stdin="", timeout=0):
        calls.append((argv, stdin))
        return made.codes.get(argv[0], 0)
    made.utils.target_env_call = call
    return made


@pytest.mark.parametrize("copy", ["unpackfs", "rayecopy"])
def test_only_the_copy_and_the_placeholder_differ_from_the_normal_install(settings, copy):
    steps, _ = sequence.read(settings(copy))
    net = sequence.for_net(steps)
    assert net == ["rayedisk", "mount", "rayefetch", "machineid", "shellprocess@a", sequence.END, "umount"]


def test_the_window_gets_the_same_steps_and_keeps_its_pages(settings):
    folder = settings()
    sequence.rewrite(folder)
    whole = yaml.safe_load(open(folder + "/settings.conf"))
    assert whole["sequence"][0] == {"show": ["welcomeq"]} and whole["sequence"][1]["exec"][2] == "rayefetch"
    sequence.rewrite(folder)    # a second start changes nothing more
    assert yaml.safe_load(open(folder + "/settings.conf")) == whole


def test_only_the_languages_are_left_in_the_package_step(settings):
    folder = settings()
    path = pathlib.Path(folder, "modules/packages.conf")
    path.write_text("backend: apt\noperations:\n  - remove: [casper]\n  - try_install: [hunspell-fr]\n")
    sequence.rewrite(folder)
    assert yaml.safe_load(path.read_text()) == {"backend": "apt", "operations": [{"try_install": ["hunspell-fr"]}]}


def test_the_last_own_step_comes_before_the_packages_and_knows_it_is_the_end(settings):
    assert sequence.for_net(["unpackfs", "packages", "umount"]) == ["rayefetch", sequence.END, "packages", "umount"]
    folder = settings()
    sequence.rewrite(folder)
    _, files = sequence.read(folder)
    assert sequence.settings_of(sequence.END, files, folder) == {"end": True}


def test_a_setup_without_a_copy_step_is_refused(settings):
    with pytest.raises(ValueError):
        sequence.rewrite(settings("newcopy"))


def test_every_command_step_finds_its_settings(settings):
    folder = settings()
    steps, files = sequence.read(folder)
    assert sequence.settings_of("shellprocess@a", files, folder) == {"script": ["a"]}


def test_a_step_may_fail_only_when_its_settings_say_so(lib):
    lib.codes["/bin/sh"] = 1
    assert builtin.shellprocess(lib, {"script": ["-/usr/libexec/x"]}) is None
    assert builtin.shellprocess(lib, {"script": ["/usr/libexec/x"]})[1] == "/usr/libexec/x (1)"


def test_the_password_goes_through_a_pipe_and_is_forgotten(lib, tmp_path):
    for key, value in {"username": "ana", "fullname": "Ana B", "password": "s3cret!", "hostname": "ana-pc"}.items():
        lib.globalstorage.insert(key, value)
    assert builtin.users(lib, USERS) is None
    assert not any("s3cret!" in " ".join(argv) for argv, _ in lib.calls)
    assert (["chpasswd"], "ana:s3cret!\n") in lib.calls
    assert lib.globalstorage.value("password") is None
    assert (tmp_path / "etc/hostname").read_text() == "ana-pc\n"
    assert os.stat(tmp_path / "etc/sudoers.d/10-installer").st_mode & 0o777 == 0o440


def test_an_encrypted_disk_without_its_own_boot_is_refused(lib):
    root = {"mountPoint": "/", "luksMapperName": "luks-1"}
    lib.globalstorage.insert("partitions", [root])
    assert builtin.luksbootkeyfile(lib, {}) is not None
    lib.globalstorage.insert("partitions", [root, {"mountPoint": "/boot"}])
    assert builtin.luksbootkeyfile(lib, {}) is None


def test_nothing_runs_in_the_live_system_when_the_new_one_is_not_mounted():
    lib = standin.build(standin.Storage(), lambda text: None, lambda share: None)
    with pytest.raises(RuntimeError):
        lib.utils.target_env_call(["true"])


def test_a_command_that_fails_raises_with_its_output():
    lib = standin.build(standin.Storage(), lambda text: None, lambda share: None)
    said = []
    with pytest.raises(subprocess.CalledProcessError):
        lib.utils.host_env_process_output(["sh", "-c", "echo a; exit 3"], said)
    assert said == ["a\n"]


# ---- the answers
import json  # noqa: E402

import answers  # noqa: E402
import words  # noqa: E402

GOOD = {"zone": "America/Toronto", "hostname": "ana-pc", "username": "ana", "password": "s3cret!"}
ERASE, SHRINK = {"mode": "erase"}, {"mode": "shrink", "node": "/dev/sda3", "keepMin": 20, "keepMax": 40, "keepDefault": 30}
REPORT = {"firmware": "efi", "disks": [
    {"node": "/dev/sda", "id": "disk-a", "model": "A", "blocked": "", "options": [SHRINK, ERASE]},
    {"node": "/dev/sdb", "id": "disk-b", "model": "B", "blocked": "live", "options": []}]}


@pytest.mark.parametrize("change, key", [
    ({"username": "Ana"}, "username"), ({"username": "root"}, "username"), ({"hostname": "-x"}, "hostname"),
    ({"zone": "../../etc/passwd"}, "zone"), ({"password": "abc"}, "password"), ({"password": "s3cret\nroot:x"}, "password"),
    ({"password_hash": "$6$" + "a" * 40}, "password"), ({"fullname": "A:B"}, "fullname"), ({"layout": 'us"'}, "layout"),
    ({"system": "all"}, "system"), ({"sytem": "full"}, "sytem"), ({"zone": None}, "zone")])
def test_an_answer_that_cannot_be_used_is_named(change, key):
    with pytest.raises(answers.Wrong) as no:
        answers.check({**GOOD, **change}, forbidden=("root",))
    assert no.value.key == key


def test_the_answer_file_must_name_its_disk():
    for wanted in ({"mode": "erase"}, {"mode": "erase", "node": "/dev/sdc"}, {"mode": "erase", "node": "/dev/sdb"},
                   {"mode": "erase", "node": "/dev/sda", "id": "disk-b"}, {"mode": "free", "node": "/dev/sda"}, None):
        with pytest.raises(answers.Wrong):
            answers.pick(REPORT, wanted)
    assert answers.pick(REPORT, {"mode": "erase", "id": "disk-a"})[1] is ERASE


def test_the_other_system_keeps_a_size_that_is_possible():
    disk = REPORT["disks"][0]
    assert answers.for_disk_step(disk, SHRINK, False)["keep"] == 30
    with pytest.raises(answers.Wrong):
        answers.for_disk_step(disk, SHRINK, False, keep=50)


def test_the_disk_password_is_only_in_roots_own_file(tmp_path):
    full = answers.check({**GOOD, "passphrase": "open sesame"})
    shown, private = tmp_path / "a", tmp_path / "b"
    private.mkdir()
    answers.leave(full, answers.for_disk_step(REPORT["disks"][0], ERASE, True), str(shown), str(private))
    assert all("sesame" not in p.read_text() and "s3cret" not in p.read_text() for p in shown.iterdir())
    assert (private / "answer-disk-passphrase").read_text() == "open sesame"
    assert (private / "answer-disk-passphrase").stat().st_mode & 0o777 == 0o600
    assert json.loads((shown / "answer-disk").read_text())["encrypt"] is True


def test_every_language_has_the_same_places_for_values():
    import re
    for lang, own in words.WORDS.items():
        assert set(own) == set(words.WORDS["en"]), lang
        for key, text in own.items():
            assert set(re.findall(r"%\d", text)) == set(re.findall(r"%\d", words.WORDS["en"][key])), (lang, key)


# ---- the questions
import ask  # noqa: E402


def talk(*said):
    shown, left = [], list(said)
    made = ask.Questions(ask=lambda prompt: left.pop(0), hidden=lambda prompt: left.pop(0), show=shown.append)
    return made, shown, left


def test_a_disk_that_cannot_be_used_is_shown_with_the_reason():
    made, shown, _ = talk("1", "1")
    usable = {"node": "/dev/sda", "model": "A", "size": 5 * 10 ** 11, "blocked": "", "options": [{"mode": "erase"}]}
    locked = {"node": "/dev/sdb", "model": "B", "size": 10 ** 11, "blocked": "read-only", "options": []}
    made.disk(lambda: {"disks": [locked, usable]})
    assert any("/dev/sdb" in line and "read-only" in line for line in shown)


def test_the_language_packs_get_the_name_ubuntu_gives_them():
    assert answers.shared_values(answers.check({**GOOD, "locale": "fr_CA.UTF-8"}))["locale"] == "fr"


def test_a_number_that_is_no_choice_is_asked_again():
    made, shown, left = talk("0", "3", "x", "2")
    assert made.choose("t", ["a", "b"]) == 1 and not left


def test_nothing_starts_without_the_word():
    disk = {"node": "/dev/sda", "model": "A", "size": 5 * 10 ** 11}
    made, shown, _ = talk("yes")
    with pytest.raises(ask.Stop):
        made.confirm(disk, ERASE)
    assert any("DELETED" in line and "/dev/sda" in line for line in shown)
    talk("install")[0].confirm(disk, ERASE)


def test_passwords_must_match():
    made, shown, _ = talk("abcdef", "abcdeg", "abcdef", "abcdef")
    assert made.secret("password") == "abcdef"


def test_the_size_for_the_other_system_stays_in_its_limits():
    gb = 10 ** 9
    option = {"keepMin": int(50.4 * gb), "keepMax": int(99.9 * gb), "keepDefault": 70 * gb}
    made, _, left = talk("50", "100", "51")
    assert option["keepMin"] <= made.left(option) <= option["keepMax"] and not left


def test_a_usb_disk_is_never_shown_like_one_inside_the_pc():
    disk = {"model": "Ultra", "size": 64 * 10 ** 9, "node": "/dev/sdb"}
    assert "USB" in ask.named({**disk, "where": "usb-stick", "name": "SanDisk Ultra"})
    assert "SanDisk Ultra" in ask.named({**disk, "name": "SanDisk Ultra"})
    assert ask.named(disk).endswith("(/dev/sdb)") and "USB" not in ask.named(disk)


def test_a_whole_conversation_from_what_the_first_screens_wrote(tmp_path, monkeypatch):
    (tmp_path / "choices").write_text("lang=en\nlocale=en_US.UTF-8\nlayout=us\nvariant=\naccess=reader,large\n")
    disk = {"node": "/dev/sda", "model": "A", "size": 5 * 10 ** 11, "blocked": "", "options": [ERASE]}
    monkeypatch.setattr(ask, "disk_report", lambda: {"disks": [disk]})
    made, _, left = talk("1", "Europe/Paris", "1", "1", "y", "lockword", "lockword", "Ann", "raye-test-ann", "secret7",
                         "secret7", "ann-pc", "", "", "", "install")
    full, _ = made.everything(answers.started(str(tmp_path / "choices")))
    assert not left and full["username"] == "raye-test-ann" and full["passphrase"] == "lockword"
