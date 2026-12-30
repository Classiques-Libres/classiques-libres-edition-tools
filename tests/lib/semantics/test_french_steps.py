# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Direct tests of the French name_titles and abbreviations steps."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from lxml import etree

from clet.lib.semantics.french import abbreviations, name_titles, roman_numerals
from clet.lib.semantics.measurements import metric
from clet.lib.semantics.semantics_registry import rules_for
from clet.lib.typographer import Slot
from clet.lib.typography.tracked import TrackedText

if TYPE_CHECKING:
    from clet.lib.semantics.semantics_registry import Step

NT = ("z3998:name-title",)


def _found(step: Step, text: str) -> list[tuple[str, tuple[str, ...]]]:
    """Run a step and return (matched text, epub:type tokens) per edit."""
    tracked = TrackedText.from_string(text, "fr")
    edits = step(tracked, [])
    return [(text[e.start : e.end], e.pieces[0].epub_type) for e in edits]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("M. d\u2019Artagnan", [("M.", NT)]),
        ("M.\u00a0Dupont", [("M.", NT)]),
        ("Jean M. Dupont", []),
        ("J. M. Dupont", []),
        ("M. dupont", []),
        ("Mme Bovary", [("Mme", NT)]),
        ("Mme. Bovary", [("Mme.", NT)]),
        ("Mmes Bovary", [("Mmes", NT)]),
        ("Mme bovary", []),
        ("CMme Bovary", []),
        ("St-Jean et Ste Anne", [("St", ()), ("Ste", ())]),
        ("St. Jean", [("St.", ())]),
        ("St jean", []),
        ("N.B. ceci", [("N.B.", ("z3998:initialism",))]),
    ],
)
def test_name_titles(text: str, expected: list[tuple[str, tuple[str, ...]]]) -> None:
    """Name titles are wrapped only in their required context."""
    assert _found(name_titles, text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("pain, etc. et cf. ceci", [("etc.", ()), ("cf.", ())]),
        ("Etc. et etc", []),
        ("c.-à-d. oui", [("c.-à-d.", ())]),
        ("p. 12 et t. II", [("p.", ()), ("t.", ())]),
        ("chap. XIV", [("chap.", ())]),
        ("p. une page", []),
        ("en 50 av. J.-C. et", [("av. J.-C.", ("se:era",))]),
        ("av. notre ère", []),
    ],
)
def test_abbreviations(text: str, expected: list[tuple[str, tuple[str, ...]]]) -> None:
    """Abbreviations are wrapped only in their required context."""
    assert _found(abbreviations, text) == expected


def _with_sup(before: str, sup: str) -> tuple[TrackedText, list[Slot]]:
    """Build the Block_Text of ``<p>before<sup>sup</sup> siècle</p>`` with its text nodes."""
    root = etree.Element("p")
    child = etree.SubElement(root, "sup")
    child.text = sup
    slots = [Slot(root, "text"), Slot(child, "text"), Slot(child, "tail")]
    parts: list[tuple[str, int, str | None]] = [(before, 0, "fr"), (sup, 1, "fr"), (" siècle", 2, "fr")]
    return TrackedText.from_parts(parts), slots


def _romans(text: str) -> list[str]:
    """Return the numerals wrapped by ``roman_numerals`` in a one-node text."""
    tracked = TrackedText.from_string(text, "fr")
    return [text[e.start : e.end] for e in roman_numerals(tracked, [])]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Louis XIV.", ["XIV"]),
        ("Charles V et X", ["V", "X"]),
        ("MCMXIV", ["MCMXIV"]),
        ("I C D L M", []),
        ("Xavier XIXe IIII VX", []),
        ("MI DI MIX DIX CC CD CV", []),
        ("X.Y. XIV.Z X\u2060 X\u2e3a", []),
        ("XIV-XV XIV\u2019s XIV'", ["XV"]),
        ("xiv Xiv XIV2", []),
    ],
)
def test_roman_numerals_one_node(text: str, expected: list[str]) -> None:
    """Numerals need boundaries, canonical form and no blocking follower."""
    assert _romans(text) == expected


@pytest.mark.parametrize(
    ("before", "sup", "expected"),
    [
        ("XIX", "e", ["XIX"]),
        ("François I", "er", ["I"]),
        ("X", "e", ["X"]),
        ("C", "e", []),
        ("MIX", "e", []),
        ("XIX", "1", []),
        ("XIX", "o", []),
    ],
)
def test_roman_numerals_ordinal_sup(before: str, sup: str, expected: list[str]) -> None:
    """An Ordinal_Sup allows ``I`` and keeps the numeral outside the ``sup``."""
    tracked, slots = _with_sup(before, sup)
    assert [tracked.text[e.start : e.end] for e in roman_numerals(tracked, slots)] == expected


def test_roman_rule_set_registered() -> None:
    """The French Rule_Set runs name titles, abbreviations, metric then Roman numerals."""
    assert rules_for("fr") == (name_titles, abbreviations, metric, roman_numerals)
