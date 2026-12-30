# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the shared metric measurement step."""

from __future__ import annotations

import pytest

from clet.lib.semantics.edits import Edit, Piece
from clet.lib.semantics.measurements import metric
from clet.lib.typography.tracked import TrackedText

_PIECES = (Piece("\u00a0", None, (), None), Piece("km", "abbr", (), None))


def _run(text: str) -> list[Edit]:
    """Run ``metric`` on a one-node French text."""
    return metric(TrackedText.from_string(text, "fr"), [])


@pytest.mark.parametrize(
    ("text", "start", "end"), [("5 km", 1, 4), ("5km", 1, 3), ("12\u202fkm.", 2, 5), ("a 5 km", 3, 6)]
)
def test_metric_matches(text: str, start: int, end: int) -> None:
    """The edit spans the Space_Run (or gap) to the unit end."""
    assert _run(text) == [Edit(start, end, _PIECES)]


@pytest.mark.parametrize(
    "text", ["5 kms", "5 km-long", "5 km'", "5 km\u2011", "5 km2", "KM 5 KM", "5 Km", "km", "a km", "35"]
)
def test_metric_rejects(text: str) -> None:
    """Blocked followers, wrong case, missing digits and mid-word digits give no edit."""
    assert _run(text) == []


def test_metric_digit_run_must_be_maximal() -> None:
    """A run is never started after another digit."""
    assert [e.start for e in _run("12 km")] == [2]


def test_metric_requires_one_node() -> None:
    """Space and unit must lie in the node of the digits' end."""

    def two(first: str, owner_a: int, second: str, owner_b: int) -> list[Edit]:
        parts: list[tuple[str, int, str | None]] = [(first, owner_a, "fr"), (second, owner_b, "fr")]
        return metric(TrackedText.from_parts(parts), [])

    assert two("5", 0, " km", 1) == []
    assert two("5 ", 0, "km", 1) == []
    assert two("5", 0, "km", 1) == []
    assert len(two("a 5", 0, " km", 0)) == 1
