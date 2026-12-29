# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.typography.english against the former string function (Property 7)."""

from __future__ import annotations

import re

import pytest

from clet.lib.typography.english import typogrify
from clet.lib.typography.tracked import TrackedText

_NBSP = "\u00a0"
_OPENING = r"(?<![^\s(\[\u2014\u2013])"
_DASH_RE = re.compile(r"(?<=\w) +- +(?=\w)|(?<=\w) *-- *(?=\w)")


def reference_typogrify(text: str) -> str:
    """Return ``text`` as the string-level ``english.typogrify`` did before the TrackedText rewrite.

    Copied verbatim from the former implementation; reference for Property 7.
    """
    text = _DASH_RE.sub("—", text)
    text = text.replace("...", "…")
    text = text.replace(" &", f"{_NBSP}&")
    text = re.sub(_OPENING + '"', "“", text).replace('"', "”")
    return re.sub(_OPENING + "'", "\u2018", text).replace("'", "\u2019")


def _run(text: str, *, quotes: bool = True) -> tuple[str, bool]:
    """Apply the Rule_Set to a one-node text and return the result and the odd flag."""
    tracked = TrackedText.from_string(text, "en")
    tracked.active = "en"
    odd = typogrify(tracked, quotes=quotes, elements=False, paragraph=False)
    return tracked.text, odd


@pytest.mark.parametrize(
    "text",
    ["", 'He said "hi" -- it\'s Tom & Jerry...', "(\"a\") [\u2018b\u2019] x - y—'z'", "a--b a -- b 'x' \"y\" don't"],
)
def test_matches_reference_and_returns_false(text: str) -> None:
    """The rewrite gives the former output and never reports odd quotes."""
    assert _run(text) == (reference_typogrify(text), False)


def test_quotes_false_skips_quote_rules() -> None:
    """With quotes disabled, straight quotes stay but the other rules still apply."""
    assert _run('"a" it\'s... b & c', quotes=False) == ('"a" it\'s… b' + _NBSP + "& c", False)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('"Hello," he said.', "“Hello,” he said."),
        ('("a") ["b"]', "(“a”) [“b”]"),
        ("'x' and 'y'", "\u2018x\u2019 and \u2018y\u2019"),
        ("don't", "don\u2019t"),
        ("the dogs' bones", "the dogs\u2019 bones"),
        ("a--b", "a—b"),
        ("a -- b", "a—b"),
        ("a - b", "a—b"),
        ("-5 and a-b", "-5 and a-b"),
        ("Wait...", "Wait…"),
        ("Tom & Jerry", f"Tom{_NBSP}& Jerry"),
    ],
)
def test_sample_strings(text: str, expected: str) -> None:
    """Curly quotes, apostrophes, em dash, ellipsis and NBSP before ``&``."""
    assert _run(text) == (expected, False)


def test_quotes_false_keeps_straight_quotes() -> None:
    """With ``quotes=False`` straight double and single quotes are untouched."""
    assert _run("\"a\" 'b' don't", quotes=False) == ("\"a\" 'b' don't", False)


def test_is_idempotent() -> None:
    """A second pass over the output changes nothing."""
    once, _ = _run('"Hi" -- it\'s Tom & Jerry...')
    assert _run(once)[0] == once
