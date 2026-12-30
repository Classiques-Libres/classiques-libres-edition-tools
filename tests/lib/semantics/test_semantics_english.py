# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Example tests of the English Rule_Set (Requirements 7.2 to 8.8) driven through ``semanticate_tree``."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from helpers import xhtml_doc
from lxml import etree

from clet.lib.semanticator import semanticate_tree

_NBSP = "\u00a0"
_NS_DECLARATIONS = re.compile(r' xmlns(?::\w+)?="[^"]*"')


def _semanticate(body: str) -> str:
    """Semanticate an English body fragment and return the markup of the body, without namespace declarations."""
    root = etree.fromstring(xhtml_doc(body).replace("<html ", '<html xml:lang="en" ', 1).encode("utf-8"))
    semanticate_tree(root, path=Path("test.xhtml"))
    out = _NS_DECLARATIONS.sub("", etree.tostring(root[0], encoding="unicode"))
    return out.removeprefix("<body>").removesuffix("</body>")


def _abbr(text: str, epub_type: str = "") -> str:
    """Build the expected ``abbr`` markup."""
    return f'<abbr epub:type="{epub_type}">{text}</abbr>' if epub_type else f"<abbr>{text}</abbr>"


def _roman(text: str) -> str:
    """Build the expected Roman_Wrap markup."""
    return f'<span epub:type="z3998:roman">{text}</span>'


_TITLE = "z3998:name-title"
_INIT = "z3998:initialism"
_ERA = "se:era z3998:initialism"

CHANGED = [
    # 8.1 name titles
    ("Dr. Who", f"{_abbr('Dr.', _TITLE)} Who"),
    ("Mrs. Who", f"{_abbr('Mrs.', _TITLE)} Who"),
    ("M. Poirot", f"{_abbr('M.', _TITLE)} Poirot"),
    ("M. de Gaulle", f"{_abbr('M.', _TITLE)} de Gaulle"),
    # 8.2 St.
    (f"St.{_NBSP}Paul", f"{_abbr('St.', _TITLE)}{_NBSP}Paul"),
    ("St. Paul", '<abbr class="eoc">St.</abbr> Paul'),  # Req 9.3 form (b) adds eoc
    # 8.3 initialisms and compass
    ("MP", _abbr("M.P.", _INIT)),
    ("M.P", _abbr("M.P.", _INIT)),
    ("M.P.", _abbr("M.P.", _INIT)),
    ("SS", _abbr("S.S.", _INIT)),
    ("NE", _abbr("N.E.", "se:compass")),
    ("USA", _abbr("U.S.A.", "z3998:initialism z3998:place")),
    ("KC", _abbr("K.C.", "z3998:initialism z3998:name-title")),
    # 8.4 abbreviations
    ("Jan. 5", f"{_abbr('Jan.')} 5"),
    ("and etc.", f"and {_abbr('etc.')}"),
    ("inst.", '<abbr xml:lang="la">inst.</abbr>'),
    ("No. 5", f"{_abbr('No.')} 5"),
    ("p. 5", f"{_abbr('p.')} 5"),
    # 8.5
    ("i.e.", _abbr("i.e.", _INIT)),
    ("Ph.D.", _abbr("Ph. D.", _TITLE)),
    ("PhD", _abbr("Ph. D.", _TITLE)),
    ("Wm. Smith", '<abbr epub:type="z3998:given-name" class="eoc">Wm.</abbr> Smith'),
    ("3D", _abbr("3D", _INIT)),
    # 8.6 times, eras, shillings, book formats
    ("the a.m. train", f"the {_abbr('a.m.')} train"),
    ("5pm", f"5 {_abbr('p.m.')}"),
    ("10 A.M.", f"10 {_abbr('a.m.')}"),
    ("TV", _abbr("TV", _INIT)),
    ("T.V.", _abbr("TV", _INIT)),
    ("in 300 A.D. Then", f"in 300 {_abbr('AD', _ERA)}. Then"),
    ("A.D. 300 was", f"{_abbr('AD', _ERA)} 300 was"),
    ("5s.", f"5{_abbr('s.')}"),
    ("8vo", _abbr("8vo")),
    # 7.1 metric, 7.5 no roman span
    ("5 km", f"5{_NBSP}{_abbr('km')}"),
    ("5km", f"5{_NBSP}{_abbr('km')}"),
    ("5 ml", f"5{_NBSP}{_abbr('ml')}"),
    # 7.2 imperial
    ("3 ft", f"3{_NBSP}{_abbr('ft.')}"),
    ("3 ft.", f"3{_NBSP}{_abbr('ft.')}"),
    ("3ft", f"3{_NBSP}{_abbr('ft.')}"),
    # 7.3 inches
    ("12 in.", f"12{_NBSP}{_abbr('in.')}"),
    ("No. 12 in.", f"{_abbr('No.')} 12 in."),
    # 7.4 speed and power
    ("60 mph", f"60{_NBSP}{_abbr('mph')}"),
    ("60 m.p.h.", f"60{_NBSP}{_abbr('mph')}"),
    ("60 HP", f"60{_NBSP}{_abbr('hp')}"),
    # 8.7 Roman numerals
    ("Henry VIII", f"Henry {_roman('VIII')}"),
    ("Louis XIV.", f"Louis {_roman('XIV')}."),
    ("XIXth", f"{_roman('XIX')}th"),
    ("iv", _roman("iv")),
    ("i", _roman("i")),
    ("Chapter V", f"Chapter {_roman('V')}"),
]

UNCHANGED = [
    # 8.1, 8.8
    "Dr Who",
    "mr. Who",
    "M. poirot",
    "Hercule M. Poirot",
    "J. M. Poirot",
    "the M. Poirot",
    "St",
    # 8.3
    "MPs",
    # 8.4, 8.8
    "etc",
    "ETC.",
    "No.",
    "p. five",
    "Chap.",
    # 8.5
    "5D",
    # 8.6, 8.8
    "I am here",
    "am",
    # 7.2 to 7.4, 7.6
    "5 KM",
    "5 kms",
    "5 km-long",
    "km",
    "3 Ft",
    "3 fts",
    "3 ft-long",
    "$3 ft",
    "12 in",
    "60 mphs",
    "the ft",
    # 7.7
    "5 <i>km</i>",
    "5<i> km</i>",
    # 8.7, 8.8 (``V`` and U+2060 U+2E3A: obscured name)
    "list",
    "mix",
    "Mix",
    "Xi",
    "MI",
    "MIX",
    "IIII",
    "VX",
    "Chapter I",
    "C",
    "D",
    "L",
    "M",
    "c",
    "d",
    "l",
    "m",
    "V\u2060\u2e3a",
]


@pytest.mark.parametrize(("source", "expected"), CHANGED)
def test_exact_markup(source: str, expected: str) -> None:
    """Each WHEN clause produces its exact markup (a trailing word keeps Requirement 9.3 ``eoc`` out of the way)."""
    assert _semanticate(f"<p>{source} here</p>") == f"<p>{expected} here</p>"


@pytest.mark.parametrize("source", UNCHANGED)
def test_unchanged(source: str) -> None:
    """Each IF/ubiquitous leave-unchanged clause returns its input."""
    markup = f"<p>{source} here</p>"
    assert _semanticate(markup) == markup
