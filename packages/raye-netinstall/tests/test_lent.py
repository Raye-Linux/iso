# SPDX-License-Identifier: GPL-3.0-or-later
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "usr/lib/calamares/modules/rayefetch"))
import lent  # noqa: E402


def test_only_steps_inside_the_new_system_are_read(tmp_path):
    (tmp_path / "shellprocess_a.conf").write_text('dontChroot: false\nscript:\n    - "-/usr/libexec/raye-efi-entry"\n')
    (tmp_path / "shellprocess_b.conf").write_text("dontChroot: true\nscript:\n    - /usr/libexec/part1 ${ROOT}\n")
    (tmp_path / "shellprocess_c.conf").write_text("script:\n    - command: /usr/libexec/part2 x\n      timeout: 3\n")
    assert lent.programs(str(tmp_path / "shellprocess*.conf")) == ["/usr/libexec/raye-efi-entry", "/usr/libexec/part2"]


def test_what_the_new_system_has_stays_and_the_rest_is_taken_back(tmp_path):
    live, root, kept = tmp_path / "live", tmp_path / "root", str(tmp_path / "kept")
    for top, names in ((live, "ab"), (root, "b")):
        (top / "usr/libexec").mkdir(parents=True)
        for name in names:
            (top / "usr/libexec" / name).write_text(top.name)
    names = ["/usr/libexec/a", "/usr/libexec/b", "/usr/libexec/gone"]
    assert lent.lend(str(root), names, str(live), kept) == ["/usr/libexec/a"]
    assert (root / "usr/libexec/a").read_text() == "live" and (root / "usr/libexec/b").read_text() == "root"
    lent.take_back(str(root), kept)
    assert [p.name for p in (root / "usr/libexec").iterdir()] == ["b"]
