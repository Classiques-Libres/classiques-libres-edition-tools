# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property tests for the typography Rule_Sets."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

# pytest's default import mode puts this directory on sys.path (no tests package).
from test_english import reference_typogrify  # pyright: ignore[reportMissingImports]

from clet.lib.typography.english import typogrify as english_typogrify
from clet.lib.typography.tracked import TrackedText
from clet.lib.typography.typography_registry import rules_for

_ALPHABET = "abcdeéÉ 0123\"'-.;:!?«»\u2014\u2013\u00a0\u202f"


def _letters_and_quotes(text: str) -> str:
    """Return ``text`` reduced to its letters and straight quotes, in order."""
    return "".join(c for c in text if c.isalpha() or c in "\"'")


# Feature: typogrify-command, Property 6: No-quotes mode keeps quotes
@settings(max_examples=200)
@given(
    key=st.sampled_from(["fr", "en"]),
    text=st.text(alphabet=_ALPHABET, max_size=60),
    paragraph=st.booleans(),
)
def test_no_quotes_mode_keeps_quotes(key: str, text: str, paragraph: bool) -> None:
    """With quotes=False, straight quotes stay and no guillemet is created."""
    tracked = TrackedText.from_string(text, key)
    tracked.active = key
    rules_for(key)(tracked, quotes=False, elements=False, paragraph=paragraph)
    result = tracked.text
    assert result.count('"') == text.count('"')
    assert result.count("'") == text.count("'")
    assert _letters_and_quotes(result) == _letters_and_quotes(text)
    assert result.count("«") <= text.count("«")
    assert result.count("»") <= text.count("»")


# Feature: typogrify-command, Property 7: English rules match the former implementation
@settings(max_examples=200)
@given(text=st.text(alphabet="ab Z.\"'-&()[]\u2014\u2013\u2018\u00a0\n", max_size=60))
def test_english_matches_former_implementation(text: str) -> None:
    """The TrackedText English rules give the same text as the former string function."""
    tracked = TrackedText.from_string(text, "en")
    tracked.active = "en"
    assert english_typogrify(tracked, quotes=True, elements=False, paragraph=False) is False
    assert tracked.text == reference_typogrify(text)
