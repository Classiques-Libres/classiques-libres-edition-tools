# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.slug."""

from __future__ import annotations

import re
import string

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from clet.lib.slug import author_slug, slugify

_SHAPE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_SETTINGS = settings(max_examples=200)

# Text guaranteed to hold at least one character folding to a-z0-9.
_sluggable = st.tuples(st.text(), st.sampled_from("aZ09éÉœ"), st.text()).map("".join)
# Text with only ASCII punctuation, whitespace and CJK ideographs: nothing folds to a-z0-9.
_unsluggable = st.text(alphabet=string.punctuation + string.whitespace + "漢字ひらがな")


@pytest.mark.parametrize(
    ("name", "expected"),
    [("Œuvres", "oeuvres"), ("Émile Zola", "emile-zola"), ("  Les  Misérables! ", "les-miserables")],
)
def test_slugify_examples(name: str, expected: str) -> None:
    """Known names produce the expected slug."""
    assert slugify(name) == expected


@_SETTINGS
@given(_sluggable)
def test_slug_shape(name: str) -> None:
    """Feature: create-draft-command, Property 1: Slug shape.

    **Validates: Requirements 1.5, 8.1**
    """
    assert _SHAPE.match(slugify(name))


@_SETTINGS
@given(_unsluggable)
def test_unsluggable_rejected(name: str) -> None:
    """Feature: create-draft-command, Property 2: Unsluggable names are rejected.

    **Validates: Requirements 8.2**
    """
    with pytest.raises(ValueError, match="no slug"):
        slugify(name)


@_SETTINGS
@given(_sluggable)
def test_slug_idempotent(name: str) -> None:
    """Feature: create-draft-command, Property 3: Slug idempotence.

    **Validates: Requirements 8.3**
    """
    once = slugify(name)
    assert slugify(once) == once


@_SETTINGS
@given(st.lists(_sluggable, min_size=1, max_size=5))
def test_author_slug_join(authors: list[str]) -> None:
    """Feature: create-draft-command, Property 4: Author slug join.

    **Validates: Requirements 1.6**
    """
    assert author_slug(authors) == "-".join(slugify(a) for a in authors)
