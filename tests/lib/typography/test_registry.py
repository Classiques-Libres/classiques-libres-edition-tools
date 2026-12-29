# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.typography (properties 24-26 and examples)."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from clet.lib import typography
from clet.lib.typography import typography_registry
from clet.lib.typography.tracked import TrackedText
from clet.lib.typography.typography_registry import (
    apply_typography,
    register_typography,
    rule_key,
    rules_for,
)

if TYPE_CHECKING:
    from pathlib import Path

_NBSP = "\u00a0"
# Dense alphabet of characters the rules react to, plus plain letters.
_ALPHABET = "ab é1\t\n\"'«»“”\u2018\u2019:;!?-.&()[]—…" + _NBSP
_text = st.text(alphabet=_ALPHABET, max_size=300)
_any_text = st.text(max_size=300)
_RULED = st.sampled_from(["fr", "en", "fr-CA", "en-GB"])


@settings(max_examples=300)
@given(lang=_RULED, text=st.one_of(_text, _any_text))
def test_idempotence(lang: str, text: str) -> None:
    """Applying typography twice equals applying it once."""
    once = apply_typography(lang, text)
    assert apply_typography(lang, once) == once


@settings(max_examples=300)
@given(text=st.text(alphabet=_ALPHABET.replace("“", "").replace("”", "").replace(_NBSP, ""), max_size=300))
def test_no_cross_application(text: str) -> None:
    """English never adds NBSP before high marks."""
    english = apply_typography("en", text)
    assert not any(_NBSP + mark in english for mark in ":;!?")


@settings(max_examples=200)
@given(lang=st.sampled_from(["de", "xx", "zh-Hant", "es-MX"]), text=st.one_of(_text, _any_text))
def test_unknown_language_unchanged(lang: str, text: str) -> None:
    """Languages without rules return the text as given."""
    assert apply_typography(lang, text) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('"mot"', "«\u202fmot\u202f»"),
        ("http://x", "http://x"),
        ("12:30", "12:30"),
        ("Quoi ?!", "Quoi\u202f?!"),
    ],
)
def test_french_examples(text: str, expected: str) -> None:
    """Concrete French cases, including the ones that must stay untouched."""
    assert apply_typography("fr", text) == expected
    assert apply_typography("fr", expected) == expected


def test_discovers_and_dispatches_new_typography(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A new language module needs no central declaration."""
    apply_typography("en", "text")
    monkeypatch.setattr(typography_registry, "_REGISTRY", typography_registry._REGISTRY.copy())  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(typography, "__path__", [*typography.__path__, str(tmp_path)])
    (tmp_path / "example.py").write_text(
        "from clet.lib.typography.typography_registry import register_typography\n"
        "@register_typography('zz')\n"
        "def typogrify(text, *, quotes, elements, paragraph):\n"
        "    text.sub(__import__('re').compile('hello'), 'HELLO')\n"
        "    return False\n",
        encoding="utf-8",
    )
    typography_registry._load_typography.cache_clear()  # pyright: ignore[reportPrivateUsage]
    try:
        assert apply_typography("zz-XX", "hello") == "HELLO"
    finally:
        sys.modules.pop("clet.lib.typography.example", None)
        typography_registry._load_typography.cache_clear()  # pyright: ignore[reportPrivateUsage]


def test_duplicate_typography_language_rejected() -> None:
    """Duplicate identifiers cannot silently override existing rules."""
    apply_typography("en", "text")

    def rules(text: TrackedText, *, quotes: bool, elements: bool, paragraph: bool) -> bool:
        return False

    with pytest.raises(ValueError, match="Duplicate typography"):
        register_typography("en")(rules)


@pytest.mark.parametrize(
    ("tag", "key"),
    [("fr", "fr"), ("FR-ca", "fr"), (" en-GB ", "en"), ("de", None), ("", None), ("  ", None), (None, None)],
)
def test_rule_key(tag: str | None, key: str | None) -> None:
    """The key is the lowercase primary subtag of a registered language, else None."""
    assert rule_key(tag) == key


def test_rules_for_unknown_key_raises() -> None:
    """Only keys returned by rule_key have a Rule_Set."""
    rule_key("fr")
    with pytest.raises(KeyError):
        rules_for("xx")


@pytest.mark.parametrize(("tag", "text"), [("fr", '"a" ?'), ("en", '"a" don\'t')])
def test_apply_typography_uses_registered_rules(tag: str, text: str) -> None:
    """apply_typography runs the very function returned by rules_for, with quotes on."""
    key = rule_key(tag)
    assert key is not None
    calls: list[dict[str, bool]] = []
    real = rules_for(key)

    def spy(tracked: TrackedText, *, quotes: bool, elements: bool, paragraph: bool) -> bool:
        calls.append({"quotes": quotes, "elements": elements, "paragraph": paragraph})
        return real(tracked, quotes=quotes, elements=elements, paragraph=paragraph)

    expected = TrackedText.from_string(text, key)
    expected.active = key
    real(expected, quotes=True, elements=False, paragraph=False)
    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(typography_registry._REGISTRY, key, spy)  # pyright: ignore[reportPrivateUsage]
        assert apply_typography(tag, text) == expected.text
    assert calls == [{"quotes": True, "elements": False, "paragraph": False}]
