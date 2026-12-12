# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.language."""

from __future__ import annotations

import string

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from clet.lib.language import is_valid_language_tag, primary_subtag


@pytest.mark.parametrize("tag", ["fr", "en", "fra", "fr-CA", "en-GB", "zh-Hant-TW", "fr-" + "a" * 32])
def test_valid_tags(tag: str) -> None:
    """Well-formed tags are accepted."""
    assert len(tag) <= 35
    assert is_valid_language_tag(tag)


@pytest.mark.parametrize(
    "tag",
    ["", "f", "fran", "f1", "fr1", "1fr", "fr-", "fr--CA", "fr_CA", "fr CA", "fr\n", "français", "fr-" + "a" * 33],
)
def test_invalid_tags(tag: str) -> None:
    """Malformed tags are rejected."""
    assert not is_valid_language_tag(tag)


def test_primary_subtag() -> None:
    """The primary subtag is lowercased and stripped of the rest."""
    assert primary_subtag("FR-ca") == "fr"
    assert primary_subtag("fra") == "fra"


_ALNUM = set(string.ascii_letters + string.digits)


def _reference_is_valid(tag: str) -> bool:
    """Independent grammar check: split on hyphens instead of using a regex."""
    first, *rest = tag.split("-")
    return (
        len(tag) <= 35
        and 2 <= len(first) <= 3
        and all(ch in string.ascii_letters for ch in first)
        and all(part and set(part) <= _ALNUM for part in rest)
    )


# Mostly tag-like characters, plus a few outliers (underscore, space, non-ASCII, newline).
_tag_text = st.text(alphabet=string.ascii_letters + string.digits + "-" * 3 + "_ é\n", max_size=40)


# Feature: create-draft-command, Property 5: Language tag grammar
@settings(max_examples=300)
@given(tag=st.one_of(_tag_text, st.from_regex(r"[a-z]{2,3}(-[A-Za-z0-9]{1,8}){0,5}", fullmatch=True)))
def test_language_tag_grammar_matches_reference(tag: str) -> None:
    """Validation agrees with the independent reference grammar.

    **Validates: Requirements 1.3, 2.1, 2.2, 2.3**
    """
    assert is_valid_language_tag(tag) == _reference_is_valid(tag)
