# SPDX-License-Identifier: GPL-3.0-or-later
"""The notices and screens raye-base writes itself speak Spanish, German,
Brazilian Portuguese and Italian too (keys "es", "de", "pt", "it": the
language part of LANG, so pt_PT reads Brazil's words).

Every table has every English key, the same {placeholders}, and no
sentence left in English; and the script picks the language from LANG.
"""
import importlib.machinery
import importlib.util
import json
import re
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest

TOP = Path(__file__).resolve().parent.parent
NEW = ("es", "de", "pt", "it", "hu", "ru", "uk")
TABLES = [("release/drivers/raye-hw-notice", "WORDS"), ("release/notices/raye-notices", "WORDS"),
          ("release/notices/raye-restart-notice", "WORDS"),
          ("release/notices/raye-restart-notice", "REASONS"), ("release/sleep/raye-sleep-guard", "WORDS"),
          ("release/lightmode/raye-light-mode", "WORDS"), ("release/print/raye-pdf-save", "WORDS"),
          ("release/recovery/raye-earlier-states", "WORDS"), ("release/recovery/raye-earlier-states", "TITLES")]


def load(path):
    loader = importlib.machinery.SourceFileLoader(re.sub(r"\W", "_", path), str(TOP / path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def sentence(text):
    return len(re.findall(r"[A-Za-z]{2,}", re.sub(r"\{\w+\}", "", text))) >= 3


def check(en, other, where):
    if isinstance(en, str):
        assert other, where
        assert sorted(re.findall(r"\{\w+\}", other)) == sorted(re.findall(r"\{\w+\}", en)), where
        if sentence(en):
            assert other != en, f"{where} left in English"
        return
    assert sorted(other) == sorted(en), f"{where}: keys differ"
    for key in en:
        check(en[key], other[key], f"{where}.{key}")


@pytest.mark.parametrize("path,name", TABLES)
def test_tables(path, name):
    module = load(path)
    table = getattr(module, name, None)
    if table is None:
        pytest.skip(f"{path} has no {name}")
    for lang in NEW:
        assert lang in table, f"{path}: {name} has no {lang}"
        check(table["en"], table[lang], f"{path} {name}[{lang}]")


@pytest.mark.parametrize("path", ["release/notices/raye-notices", "release/notices/raye-restart-notice",
                                  "release/sleep/raye-sleep-guard", "release/lightmode/raye-light-mode",
                                  "release/print/raye-pdf-save", "release/drivers/raye-hw-notice"])
def test_language_from_lang(path):
    module = load(path)
    for env, want in (({"LANG": "es_MX.UTF-8"}, "es"), ({"LANG": "de_AT.UTF-8"}, "de"),
                      ({"LANG": "pt_BR.UTF-8"}, "pt"), ({"LANG": "it_IT.UTF-8"}, "it"),
                      ({"LANG": "hu_HU.UTF-8"}, "hu"), ({"LANG": "ru_RU.UTF-8"}, "ru"),
                      ({"LANG": "uk_UA.UTF-8"}, "uk"), ({"LANG": "nl_NL.UTF-8"}, "en")):
        assert module.language(env) == want, (path, env)


@pytest.mark.parametrize("lang", NEW)
def test_crash_words(lang):
    en = json.loads((TOP / "release/crash/locale/en.json").read_text(encoding="utf-8"))
    other = json.loads((TOP / f"release/crash/locale/{lang}.json").read_text(encoding="utf-8"))
    assert list(other) == list(en)


def test_print_queue_name():
    script = (TOP / "release/print/raye-print-to-pdf").read_text(encoding="utf-8")
    for lang in NEW:
        assert re.search(rf"^\s+{lang}\*\) name=", script, re.M), lang


ALL = ("fr",) + NEW
POLICIES = sorted(str(p.relative_to(TOP)) for p in TOP.glob("release/*/*.policy"))


@pytest.mark.parametrize("path", POLICIES)
def test_admin_prompts(path):
    root = ElementTree.parse(TOP / path).getroot()
    xml_lang = "{http://www.w3.org/XML/1998/namespace}lang"
    for action in root.iter("action"):
        for tag in ("description", "message"):
            have = {e.get(xml_lang) for e in action.findall(tag)}
            want = {None, "de", "es", "fr", "hu", "it", "pt_BR", "ru", "uk"}
            assert not want - have, f"{path} {action.get('id')} {tag}: {want - have}"


def test_chromebook_sound_tip(monkeypatch):
    module = load("release/chromebook/raye-chromebook")
    for lang in ALL:
        assert lang in module.WORDS, lang
        assert len(module.WORDS[lang]) == len(module.WORDS["en"]) and all(module.WORDS[lang]), lang
    for name in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(name, raising=False)
    for lang in ALL:
        monkeypatch.setenv("LANG", f"{lang}_XX.UTF-8")
        assert module.language() == lang
    # the handbook is not written in every language: its link stays a real page
    assert set(module.HANDBOOK_LANGS) == {"en", "fr", "ru", "uk"}


# the shell scripts keep their words in one function, msg KEY, keyed $ui.KEY
SHELL = ["release/windows/raye-run-windows", "release/windows/raye-windows-install-into"]


def shell_words(path):
    script = (TOP / path).read_text(encoding="utf-8")
    match = re.search(r"^ui_language\(\) \{.*?^\}\n.*?^msg\(\) \{.*?^\}\n", script, re.M | re.S)
    assert match, f"{path} has no ui_language() and msg()"
    keys = sorted(set(re.findall(r"^\s+en\.(\w+)\)", match[0], re.M)))
    assert keys, path
    return script, match[0], keys


def shell_say(functions, lang, key):
    run = subprocess.run(["sh", "-c", functions + 'ui=$(ui_language); msg "$1"', "sh", key],
                         env={"LANG": lang, "PATH": "/usr/bin:/bin"}, capture_output=True, text=True, check=True)
    return run.stdout.rstrip("\n")


@pytest.mark.parametrize("path", SHELL)
def test_shell_words(path):
    script, functions, keys = shell_words(path)
    used = set(re.findall(r"\bmsg (\w+)", script.replace(functions, "")))
    assert used == set(keys), path
    for key in keys:
        english = shell_say(functions, "en_US.UTF-8", key)
        for lang in ALL:
            text = shell_say(functions, f"{lang}_XX.UTF-8", key)
            assert text, f"{lang}.{key}"
            assert text.count("%s") == english.count("%s"), f"{lang}.{key}"
            if sentence(english.replace("%s", "")):
                assert text != english, f"{lang}.{key} left in English"


def test_terminal_commands():
    module = load("release/windows/raye-windows-command")
    for lang in ALL:
        check(module.WORDS["en"], module.WORDS[lang], f"raye-windows-command {lang}")


def test_windows_programs_folder():
    module = load("release/windows/raye-windows-programs")
    for lang in ALL:
        assert module.FOLDERS.get(lang), lang
        key = "pt_BR" if lang == "pt" else lang
        assert f"X-KDE-Submenu[{key}]=" in module.MENU_HEAD, lang
