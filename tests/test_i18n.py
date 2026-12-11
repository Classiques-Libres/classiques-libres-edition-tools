# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.i18n."""

import importlib.resources
import json
from typing import Any

import pytest

from clet.i18n import LOCALES_PACKAGE, MISSING_TRANSLATION, TRANSLATION_TABLES, I18n

DESCRIPTION_KEYS = [
    ("clet.cli", "description"),
    ("clet.commands.create_draft", "description.short"),
]


def load(lang: str) -> dict[str, Any]:
    """Read a locale file straight from the package."""
    with importlib.resources.open_text(LOCALES_PACKAGE, f"{lang}.json") as file:
        return json.load(file)


@pytest.mark.parametrize("lang", ["en", "fr"])
@pytest.mark.parametrize(("ns", "key"), DESCRIPTION_KEYS)
def test_existing_key_matches_json(lang: str, ns: str, key: str) -> None:
    """An existing key returns the JSON value, not the marker."""
    result = I18n(ns, lang).gettranslation(key)
    assert result == load(lang)[ns][key]
    assert result != MISSING_TRANSLATION


def test_unknown_locale_falls_back_to_en() -> None:
    """An unknown locale uses the en strings."""
    assert I18n("clet.cli", "zz").gettranslation("description") == load("en")["clet.cli"]["description"]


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
    en = load("en")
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
    assert t.gettranslation("description", lang=lang) == load(expected)["clet.cli"]["description"]
    assert t.gettranslation("description") == load("en")["clet.cli"]["description"]


@pytest.mark.parametrize(
    ("loc", "expected"),
    [
        (("fr_FR", "UTF-8"), "fr"),
        (("xx_XX", "UTF-8"), "en"),
        (("French_France", "1252"), "fr"),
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
    assert result == load(expected)["clet.cli"]["description"]
