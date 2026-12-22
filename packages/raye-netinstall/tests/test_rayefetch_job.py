# SPDX-License-Identifier: GPL-3.0-or-later
"""The download step refuses before it writes, and names a dying disk."""
import importlib.util
import pathlib
import sys
import types

import pytest

HERE = pathlib.Path(__file__).parent.parent / "usr/lib/calamares/modules/rayefetch"


@pytest.fixture
def job(monkeypatch, tmp_path):
    quiet = types.SimpleNamespace(debug=lambda t: None, warning=lambda t: None)
    fake = types.SimpleNamespace(
        utils=quiet, globalstorage=types.SimpleNamespace(value=lambda key: str(tmp_path)),
        job=types.SimpleNamespace(working_path=str(HERE), configuration={}, setprogress=lambda share: None))
    monkeypatch.setitem(sys.modules, "libcalamares", fake)
    spec = importlib.util.spec_from_file_location("rayefetch_main", HERE / "main.py")
    made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    for name in ("CHOICES", "SYSTEM"):
        monkeypatch.setattr(made, name, str(tmp_path / name))
    monkeypatch.setattr(made.os.path, "ismount", lambda path: True)
    monkeypatch.setattr(made.disk, "media_is_bad", lambda: False)
    monkeypatch.setattr(made.disk, "free_bytes", lambda path: 40 * 1000 ** 3)
    monkeypatch.setattr(made.disk, "target_names", lambda root: {"sda2", "sda"})
    monkeypatch.setattr(made.disk, "flush", lambda root: [])
    monkeypatch.setattr(made, "fetch", lambda root, system: None)
    monkeypatch.setattr(made.lent, "KEPT", str(tmp_path / "lent"))
    monkeypatch.setattr(made.lent, "programs", lambda: [])
    return made


def kernel_says(job, monkeypatch, *lines):
    monkeypatch.setattr(job.disk, "KernelLog", lambda: types.SimpleNamespace(lines=lambda: list(lines)))


def test_a_disk_too_small_is_refused_before_the_download(job, monkeypatch):
    monkeypatch.setattr(job.disk, "free_bytes", lambda path: 9 * 1000 ** 3)
    monkeypatch.setattr(job, "fetch", lambda root, system: pytest.fail("it started"))
    said = job.run()[1]
    assert "COPY-FULL" in said and "13.0 GB" in said and "9.0 GB" in said


def test_a_second_try_is_not_refused_for_what_the_first_downloaded(job, monkeypatch, tmp_path):
    (tmp_path / job.DONE).mkdir(parents=True)
    monkeypatch.setattr(job.disk, "free_bytes", lambda path: 9 * 1000 ** 3)
    kernel_says(job, monkeypatch)
    assert job.run() is None


def test_a_stick_known_to_be_bad_stops_it(job, monkeypatch):
    monkeypatch.setattr(job.disk, "media_is_bad", lambda: True)
    assert "COPY-STICK" in job.run()[1]


def test_a_write_the_disk_lost_after_a_good_install_is_a_failure(job, monkeypatch):
    kernel_says(job, monkeypatch, "I/O error, dev sda, sector 5 op 0x1:(WRITE) flags 0x0")
    assert "COPY-DISK" in job.run()[1]


def test_a_full_disk_found_by_the_last_flush_says_so(job, monkeypatch):
    kernel_says(job, monkeypatch)
    monkeypatch.setattr(job.disk, "flush", lambda root: ["sync: error syncing '/x': No space left on device"])
    assert "COPY-FULL" in job.run()[1]


def test_a_dying_disk_is_named_instead_of_the_package_it_broke(job, monkeypatch):
    kernel_says(job, monkeypatch, "I/O error, dev sda, sector 5 op 0x1:(WRITE) flags 0x0")

    def fetch(root, system):
        raise job.Stopped(job.core.BROKEN, ["E: Sub-process /usr/bin/dpkg returned an error code (1)"])
    monkeypatch.setattr(job, "fetch", fetch)
    assert "COPY-DISK" in job.run()[1]


def test_a_missing_file_is_named(job, monkeypatch):
    kernel_says(job, monkeypatch)

    def fetch(root, system):
        raise job.Stopped(job.core.MISSING, ["E: Failed to fetch https://x/pool/raye-wine_1_amd64.deb  404  Not Found"])
    monkeypatch.setattr(job, "fetch", fetch)
    said = job.run()[1]
    assert "raye-wine_1_amd64.deb" in said.splitlines()[0] and "FETCH-MISSING" in said


def signed_wrong(host):
    return 100, [f"Err:2 http://{host} resolute InRelease",
                 "E: The repository 'mirror+file:/x resolute InRelease' is not signed."]


class Order:
    best = 0

    def __init__(self):
        self.asked = []

    def order(self, bad=()):
        self.asked.append(sorted(bad))


def test_a_server_with_a_wrong_signature_is_put_last_and_the_next_one_asked(job, monkeypatch, tmp_path):
    said, servers = iter([signed_wrong("one"), signed_wrong("two"), (0, ["good"])]), Order()
    monkeypatch.setattr(job, "listen", lambda *a: next(said))
    assert job.patiently(["x"], str(tmp_path), servers=servers) == ["good"]
    assert servers.asked == [["one"], ["one", "two"]]


def test_a_wrong_signature_from_every_server_is_an_end(job, monkeypatch, tmp_path):
    monkeypatch.setattr(job, "listen", lambda *a: signed_wrong("one"))
    with pytest.raises(job.Stopped) as why:
        job.patiently(["x"], str(tmp_path), servers=Order())
    assert why.value.code == job.core.SIGNATURE


def test_a_program_missing_from_setup_stops_the_install_and_is_named(job, monkeypatch):
    monkeypatch.setattr(job.lent, "programs", lambda: ["/usr/libexec/raye-not-there"])
    title, text = job.run()
    assert job.core.PROGRAM in text and "/usr/libexec/raye-not-there" in text


def disk_with(root, efi):
    names = ["boot/vmlinuz-7-generic", "boot/initrd.img-7-generic"]
    names += ["boot/efi/EFI/ubuntu/shimx64.efi", "boot/efi/EFI/ubuntu/grubx64.efi",
              "boot/efi/EFI/BOOT/bootx64.efi"] if efi else ["boot/grub/i386-pc/core.img"]
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"x" * 1_000_001)
    (root / "boot/grub").mkdir(exist_ok=True)
    (root / "boot/grub/grub.cfg").write_text("menuentry 'Raye' {\n\tlinux\t/vmlinuz-7-generic root=x\n}\n")
    return names


@pytest.mark.parametrize("efi", [True, False])
def test_anything_the_start_needs_is_missed(job, monkeypatch, tmp_path, efi):
    monkeypatch.setattr(job, "EFI", str(tmp_path) if efi else str(tmp_path / "none"))
    monkeypatch.setattr(job, "check", lambda root: None)
    monkeypatch.setattr(job.libcalamares.job, "configuration", {"end": True})
    ran = []
    monkeypatch.setattr(job, "listen", lambda argv, span=None: ran.append(argv[-1]) or (1, ["it failed"]))
    names = disk_with(tmp_path, efi) + ["boot/grub/grub.cfg"]
    assert job.run() is None and ran == [job.UPDATE_DONE]
    for name in names:
        kept = (tmp_path / name).read_bytes()
        (tmp_path / name).write_bytes(b"")
        assert job.core.START in job.run()[1], name
        (tmp_path / name).write_bytes(kept)


def test_languages_are_not_built_while_the_packages_install(job, monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(job, "patiently", lambda *a, **k: None)
    monkeypatch.setattr(job, "once", lambda argv, span=None: ran.append(argv))
    job.install(str(tmp_path), ["raye-desktop"], None, None, None)
    path = next(a for a in ran[0] if a.startswith("DPkg::Path=")).split("=")[1].split(":")
    assert path[0].startswith("/" + job.DONE) and "/usr/sbin" in path
    assert job.os.access(str(tmp_path) + path[0] + "/locale-gen", job.os.X_OK)


def test_with_efi_the_raye_kernel_alone_is_not_enough(job, tmp_path):
    disk_with(tmp_path, True)
    assert job.ready.lacks(str(tmp_path), True) == []
    for name in ("vmlinuz-", "initrd.img-"):
        (tmp_path / "boot" / (name + "7-generic")).rename(tmp_path / "boot" / (name + "7-raye"))
    (tmp_path / "boot/grub/grub.cfg").write_text("\tlinux /vmlinuz-7-raye root=x\n")
    assert len(job.ready.lacks(str(tmp_path), True)) == 1
