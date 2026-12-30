# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Direct tests of the English semantic steps."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from clet.lib.semantics.english import (
    abbreviations,
    initialisms,
    measurements,
    name_titles,
    roman_numerals,
    time_era,
)
from clet.lib.semantics.measurements import metric
from clet.lib.semantics.semantics_registry import rules_for
from clet.lib.typography.tracked import TrackedText

if TYPE_CHECKING:
    from clet.lib.semantics.edits import Edit
    from clet.lib.semantics.semantics_registry import Step


def _render(step: Step, text: str) -> str:
    """Apply the (non-overlapping) edits of a step to a text, rendering elements as markup."""
    edits: list[Edit] = step(TrackedText.from_string(text, "en"), [])
    out: list[str] = []
    pos = 0
    for edit in edits:
        out.append(text[pos : edit.start])
        for piece in edit.pieces:
            if piece.tag is None:
                out.append(piece.text)
                continue
            attrs = (f' epub:type="{" ".join(piece.epub_type)}"' if piece.epub_type else "") + (
                f' xml:lang="{piece.xml_lang}"' if piece.xml_lang else ""
            )
            out.append(f"<{piece.tag}{attrs}>{piece.text}</{piece.tag}>")
        pos = edit.end
    return "".join(out) + text[pos:]


def _title(text: str) -> str:
    """Wrap ``text`` in an expected name-title abbr."""
    return f'<abbr epub:type="z3998:name-title">{text}</abbr>'


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("Dr. Who", f"{_title('Dr.')} Who"),
        ("Dr Who", "Dr Who"),
        ("mr. Who", "mr. Who"),
        ("M. Poirot", f"{_title('M.')} Poirot"),
        ("M. de Sade", f"{_title('M.')} de Sade"),
        ("Jean M. Poirot", "Jean M. Poirot"),
        ("J. M. Poirot", "J. M. Poirot"),
        ("the M. Poirot", "the M. Poirot"),
        ("M. poirot", "M. poirot"),
        ("St.\u00a0Paul", f"{_title('St.')}\u00a0Paul"),
        ("St. Paul", "<abbr>St.</abbr> Paul"),
        ("St.", "<abbr>St.</abbr>"),
        ("St Paul", "St Paul"),
    ],
)
def test_name_titles(source: str, expected: str) -> None:
    """Name titles need their period; ``M.`` and ``St.`` follow their context rules."""
    assert _render(name_titles, source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("MP", '<abbr epub:type="z3998:initialism">M.P.</abbr>'),
        ("M.P", '<abbr epub:type="z3998:initialism">M.P.</abbr>'),
        ("M.P.", '<abbr epub:type="z3998:initialism">M.P.</abbr>'),
        ("SS", '<abbr epub:type="z3998:initialism">S.S.</abbr>'),
        ("NE", '<abbr epub:type="se:compass">N.E.</abbr>'),
        ("USA", '<abbr epub:type="z3998:initialism z3998:place">U.S.A.</abbr>'),
        ("the QC.", 'the <abbr epub:type="z3998:initialism z3998:name-title">Q.C.</abbr>'),
        ("MPs", "MPs"),
        ("xMP", "xMP"),
        ("MP-3", "MP-3"),
        ("NATO", "NATO"),
    ],
)
def test_initialisms(source: str, expected: str) -> None:
    """Fixed initialisms and compass sequences are rewritten to dotted form."""
    assert _render(initialisms, source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("etc.", "<abbr>etc.</abbr>"),
        ("etc", "etc"),
        ("ETC.", "ETC."),
        ("Sept. 5", "<abbr>Sept.</abbr> 5"),
        ("No. 5", "<abbr>No.</abbr> 5"),
        ("No. five", "No. five"),
        ("p. 12", "<abbr>p.</abbr> 12"),
        ("p.", "p."),
        ("inst.", '<abbr xml:lang="la">inst.</abbr>'),
        ("i.e.", '<abbr epub:type="z3998:initialism">i.e.</abbr>'),
        ("Ph.D.", '<abbr epub:type="z3998:name-title">Ph. D.</abbr>'),
        ("Ph. D", '<abbr epub:type="z3998:name-title">Ph. D.</abbr>'),
        ("PhD", '<abbr epub:type="z3998:name-title">Ph. D.</abbr>'),
        ("PhDs", "PhDs"),
        ("Wm.", '<abbr epub:type="z3998:given-name">Wm.</abbr>'),
        ("3D", '<abbr epub:type="z3998:initialism">3D</abbr>'),
        ("5D", "5D"),
        ("13D", "13D"),
    ],
)
def test_abbreviations(source: str, expected: str) -> None:
    """Abbreviations need their period and context; ``Ph.D.`` is normalized."""
    assert _render(abbreviations, source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("3 ft", "3\u00a0<abbr>ft.</abbr>"),
        ("3 ft.", "3\u00a0<abbr>ft.</abbr>"),
        ("3ft", "3\u00a0<abbr>ft.</abbr>"),
        ("½ lbs", "½\u00a0<abbr>lbs.</abbr>"),
        ("5 yds.", "5\u00a0<abbr>yds.</abbr>"),
        ("Ft", "Ft"),
        ("3 Ft", "3 Ft"),
        ("ft", "ft"),
        ("$3 oz", "$3 oz"),
        ("1,5 oz", "1,5 oz"),
        ("3 fts", "3 fts"),
        ("3 ft-long", "3 ft-long"),
        ("12 in.", "12\u00a0<abbr>in.</abbr>"),
        ("12 in", "12 in"),
        ("No. 12 in.", "No. 12 in."),
        ("number 12 in.", "number 12 in."),
        ("60 mph", "60\u00a0<abbr>mph</abbr>"),
        ("60mph", "60\u00a0<abbr>mph</abbr>"),
        ("60 m.p.h.", "60\u00a0<abbr>mph</abbr>"),
        ("60 MPH", "60\u00a0<abbr>mph</abbr>"),
        ("60 mph.", "60\u00a0<abbr>mph</abbr>."),
        ("5 h.p. engine", "5\u00a0<abbr>hp</abbr> engine"),
        ("5 hpa", "5 hpa"),
        ("mph", "mph"),
        ("5 km", "5 km"),
    ],
)
def test_measurements(source: str, expected: str) -> None:
    """Imperial units get an NBSP and a dotted ``abbr``; ``mph`` and ``hp`` are normalized."""
    assert _render(measurements, source) == expected


def test_measurements_need_one_node() -> None:
    """A unit in another node than the digits is left unchanged (Req 7.7)."""
    assert measurements(TrackedText.from_parts([("5 ft", 0, "en")]), []) != []
    assert measurements(TrackedText.from_parts([("5", 0, "en"), (" ft", 1, "en")]), []) == []


_ERA = "se:era z3998:initialism"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("at a.m.", "at <abbr>a.m.</abbr>"),
        ("at p. m.", "at <abbr>p.m.</abbr>"),
        ("5pm", "5 <abbr>p.m.</abbr>"),
        ("10 A.M.", "10 <abbr>a.m.</abbr>"),
        ("12 pm.", "12 <abbr>p.m.</abbr>"),
        ("5 a.m.", "5 <abbr>a.m.</abbr>"),
        ("am", "am"),
        ("5 amazing", "5 amazing"),
        ("123 a.m.", "123 a.m."),
        ("the TV", 'the <abbr epub:type="z3998:initialism">TV</abbr>'),
        ("T.V. is", '<abbr epub:type="z3998:initialism">TV</abbr> is'),
        ("TVs", "TVs"),
        ("in 50 AD", f'in 50 <abbr epub:type="{_ERA}">AD</abbr>'),
        ("in 50 B.C. Then", f'in 50 <abbr epub:type="{_ERA}">BC</abbr>. Then'),
        ("in 50 A.D.", f'in 50 <abbr epub:type="{_ERA}">AD</abbr>.'),
        ("“in 50 A.D.”", f'“in 50 <abbr epub:type="{_ERA}">AD</abbr>.”'),
        ("A.D. 50", f'<abbr epub:type="{_ERA}">AD</abbr> 50'),
        ("A.D. then", f'<abbr epub:type="{_ERA}">AD</abbr> then'),
        ("ADs", "ADs"),
        ("5s.", "5<abbr>s.</abbr>"),
        ("5d. more", "5<abbr>d.</abbr> more"),
        ("5s", "5s"),
        ("s.", "s."),
        ("a 4to", "a <abbr>4to</abbr>"),
        ("8vo.", "<abbr>8vo</abbr>."),
        ("64mo", "<abbr>64mo</abbr>"),
        ("14to", "14to"),
        ("8vos", "8vos"),
    ],
)
def test_time_era(source: str, expected: str) -> None:
    """Times, eras, ``s.``/``d.`` and book formats follow Req 8.6."""
    assert _render(time_era, source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("Henry VIII", 'Henry <span epub:type="z3998:roman">VIII</span>'),
        ("chapter xiv", 'chapter <span epub:type="z3998:roman">xiv</span>'),
        ("the XIXth century", 'the <span epub:type="z3998:roman">XIX</span>th century'),
        ("the XXIst", 'the <span epub:type="z3998:roman">XXI</span>st'),
        ("Charles V", 'Charles <span epub:type="z3998:roman">V</span>'),
        ("vol. x", 'vol. <span epub:type="z3998:roman">x</span>'),
        ("see i", 'see <span epub:type="z3998:roman">i</span>'),
        ("list", "list"),
        ("xivth", "xivth"),
        ("Xi", "Xi"),
        ("Mix", "Mix"),
        ("MI", "MI"),
        ("mix", "mix"),
        ("IIII", "IIII"),
        ("VX", "VX"),
        ("I C D L M c d l m", "I C D L M c d l m"),
        ("V\u2060\u2e3a", "V\u2060\u2e3a"),
        ("x\u2060\u2e3a", "x\u2060\u2e3a"),
        ("XIV-long", "XIV-long"),
        ("MCM\u2019s", "MCM\u2019s"),
        ("LXIV", '<span epub:type="z3998:roman">LXIV</span>'),
    ],
)
def test_roman_numerals(source: str, expected: str) -> None:
    """English Roman numerals: case, suffix, exclusions, single letters (Req 8.7, 8.8)."""
    assert _render(roman_numerals, source) == expected


def test_english_rule_set_order() -> None:
    """The shared metric step sits after the English measurements and before roman_numerals (Req 3.8, 7.5)."""
    assert rules_for("en") == (name_titles, initialisms, abbreviations, measurements, time_era, metric, roman_numerals)
