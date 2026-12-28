# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.i18n."""

import ast
import importlib.resources
import json
from pathlib import Path
from typing import Any

import pytest

from clet.i18n import LOCALES_PACKAGE, MISSING_TRANSLATION, TRANSLATION_TABLES, I18n

DESCRIPTION_KEYS = [
    ("clet.cli", "description"),
    ("clet.commands.create_draft", "description.short"),
]
SRC = importlib.resources.files("clet")


def load_translation_table_for(lang: str) -> dict[str, Any]:
    """Read a locale file straight from the package."""
    with importlib.resources.open_text(LOCALES_PACKAGE, f"{lang}.json") as file:
        return json.load(file)


def used_keys() -> set[tuple[str, str]]:
    """Collect ``(namespace, key)`` for every ``_("literal"[, "ns"])`` call in src/clet."""
    found: set[tuple[str, str]] = set()
    root = Path(str(SRC))
    for path in root.rglob("*.py"):
        module = ".".join(path.relative_to(root.parent).with_suffix("").parts)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_"):
                continue
            args = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if args and len(args) == len(node.args):
                found.add((args[1] if len(args) > 1 else module, args[0]))
    return found


def parity_problems(en: dict[str, Any], fr: dict[str, Any]) -> set[tuple[str, str]]:
    """Return the ``(namespace, key)`` pairs present in only one of the two locale tables."""

    def keys(d: dict[str, Any]) -> set[tuple[str, str]]:
        return {(ns, k) for ns, v in d.items() for k in v}

    return keys(en) ^ keys(fr)


def test_used_keys_exist_in_both_locales() -> None:
    """Every ``_()`` key used in src/clet is in en.json and fr.json."""
    keys = used_keys()
    assert keys
    for lang in ("en", "fr"):
        table = load_translation_table_for(lang)
        assert not {(ns, k) for ns, k in keys if k not in table.get(ns, {})}, lang


def test_locale_files_have_same_keys() -> None:
    """A key present in only one locale file fails."""
    assert not parity_problems(load_translation_table_for("en"), load_translation_table_for("fr"))
    assert parity_problems({"a": {"k": "x"}}, {"a": {}}) == {("a", "k")}
    assert parity_problems({"a": {}}, {"a": {"k": "x"}}) == {("a", "k")}


@pytest.mark.parametrize("lang", ["en", "fr"])
@pytest.mark.parametrize(("ns", "key"), DESCRIPTION_KEYS)
def test_existing_key_matches_json(lang: str, ns: str, key: str) -> None:
    """An existing key returns the JSON value, not the marker."""
    result = I18n(ns, lang).gettranslation(key)
    assert result == load_translation_table_for(lang)[ns][key]
    assert result != MISSING_TRANSLATION


def test_unknown_locale_falls_back_to_en() -> None:
    """An unknown locale uses the en strings."""
    assert (
        I18n("clet.cli", "zz").gettranslation("description")
        == load_translation_table_for("en")["clet.cli"]["description"]
    )


def test_key_missing_in_locale_falls_back_to_en(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A key absent from fr is read from en."""
    monkeypatch.setitem(TRANSLATION_TABLES, "fr", {"clet.cli": {}})
    monkeypatch.setitem(TRANSLATION_TABLES, "en", {"clet.cli": {"k": "v"}})
    assert I18n("clet.cli", "fr").gettranslation("k") == "v"


@pytest.mark.parametrize(
    ("constructor_ns", "call_ns", "key"),
    [("cli", None, "nope"), ("nope", None, "description"), ("cli", "nope", "description")],
    ids=["unknown-key", "unknown-ns-constructor_ns", "unknown-ns-call"],
)
def test_missing_returns_marker(constructor_ns: str, call_ns: str | None, key: str) -> None:
    """Missing key or namespace returns the marker without raising."""
    assert I18n(constructor_ns, "en").gettranslation(key, ns=call_ns) == MISSING_TRANSLATION


def test_namespace_none_reads_top_level(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no namespace, top-level keys are read."""
    monkeypatch.setitem(TRANSLATION_TABLES, "en", {"top": "x"})
    assert I18n(None, "en").gettranslation("top") == "x"


def test_call_namespace_overrides_without_persisting() -> None:
    """A per-call namespace wins once and the constructor one stays."""
    t = I18n("clet.cli", "en")
    en = load_translation_table_for("en")
    assert (
        t.gettranslation("description.short", ns="clet.commands.create_draft")
        == en["clet.commands.create_draft"]["description.short"]
    )
    assert t.gettranslation("description") == en["clet.cli"]["description"]


@pytest.mark.parametrize(("lang", "expected"), [("xx", "en"), ("fr", "fr"), ("en", "en")], ids=["xx", "fr", "en"])
def test_call_language_overrides_without_persisting(monkeypatch: pytest.MonkeyPatch, lang: str, expected: str) -> None:
    """A per-call language wins, and an unknown one falls back to en."""
    monkeypatch.setattr("locale.getlocale", lambda: ("xx_XX", "UTF-8"))
    t = I18n("clet.cli", None)
    assert t.gettranslation("description", lang=lang) == load_translation_table_for(expected)["clet.cli"]["description"]
    assert t.gettranslation("description") == load_translation_table_for("en")["clet.cli"]["description"]


@pytest.mark.parametrize(
    ("loc", "expected"),
    [
        (("fr_FR", "UTF-8"), "fr"),
        (("xx_XX", "UTF-8"), "en"),
        (("fr_FR", "cp1252"), "fr"),
        ((None, None), "en"),
        (("", None), "en"),
    ],
    ids=["fr_FR", "xx_XX", "windows-name", "unset", "empty"],
)
def test_default_language_from_locale(
    monkeypatch: pytest.MonkeyPatch, loc: tuple[str | None, str | None], expected: str
) -> None:
    """With no language given, the system locale picks the file or en."""
    monkeypatch.setattr("locale.getlocale", lambda: loc)
    result = I18n("clet.cli", None).gettranslation("description")
    assert result == load_translation_table_for(expected)["clet.cli"]["description"]


SPLIT_FILE_MODULES = ["commands/split_file.py", "lib/chapter_splitter.py", "lib/chapter_writer.py"]


def test_split_file_keys_exist_in_both_locales() -> None:
    """Every ``_()`` key of the split-file modules is in en.json and fr.json."""
    namespaces = {"clet." + m.removesuffix(".py").replace("/", ".") for m in SPLIT_FILE_MODULES}
    keys = {(ns, k) for ns, k in used_keys() if ns in namespaces}
    assert {ns for ns, _k in keys} == namespaces
    for lang in ("en", "fr"):
        table = load_translation_table_for(lang)
        assert not {(ns, k) for ns, k in keys if k not in table.get(ns, {})}, lang


@pytest.mark.parametrize("lang", ["en", "fr"])
@pytest.mark.parametrize("key", ["force.help", "language.help"])
def test_split_file_help_not_empty(lang: str, key: str) -> None:
    """The split-file ``force`` and ``language`` help texts are non-empty."""
    assert load_translation_table_for(lang)["clet.commands.split_file"][key].strip()


@pytest.mark.parametrize("module", SPLIT_FILE_MODULES)
def test_split_file_sources_do_not_print(module: str) -> None:
    """The split-file modules log instead of calling ``print``."""
    tree = ast.parse(Path(str(SRC / module)).read_text(encoding="utf-8"))
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "print"]
