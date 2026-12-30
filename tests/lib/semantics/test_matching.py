# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the shared semantic matching helpers."""

from __future__ import annotations

import pytest

from clet.lib.semantics.matching import ROMAN, boundary_after, boundary_before, is_upper


@pytest.mark.parametrize("value", ["I", "V", "IV", "XIX", "MCMXIV", "MMMMCMXCIX"])
def test_roman_accepts_canonical(value: str) -> None:
    """Canonical subtractive numerals match fully."""
    assert ROMAN.fullmatch(value)


@pytest.mark.parametrize("value", ["", "IIII", "VX", "MMMMM", "IC"])
def test_roman_rejects_invalid(value: str) -> None:
    """Empty and non-canonical strings do not match."""
    assert ROMAN.fullmatch(value) is None


def test_boundaries() -> None:
    """Letters and digits block; sentinels, punctuation and text ends do not."""
    assert boundary_before("LXIV", 0)
    assert not boundary_before("LXIV", 1)
    assert boundary_before("a\x00X", 2)
    assert boundary_after("XIV", 3)
    assert not boundary_after("Mmes", 3)
    assert boundary_after("XIV-XV", 3)
    assert not boundary_after("a1", 1)


def test_no_boundary_inside_words() -> None:
    """A Match glued to a preceding letter has no Word_Boundary_Before."""
    assert not boundary_before("LXIV", 1)
    assert not boundary_before("CMme", 2)
    assert boundary_before("\x00Mme", 1)


def test_is_upper() -> None:
    """Only category Lu counts."""
    assert is_upper("É")
    assert not is_upper("é")
    assert not is_upper("1")
