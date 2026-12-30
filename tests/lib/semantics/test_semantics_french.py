# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Exact-markup tests of the French Rule_Set (Req 4 to 7.1) through ``semanticate_tree``."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from lxml import etree

from clet.lib.semanticator import semanticate_tree
from clet.lib.xml_io import XHTML_NS

_NBSP = "\u00a0"
_ROMAN = '<span epub:type="z3998:roman">'
_TITLE = '<abbr epub:type="z3998:name-title">'
_NS_DECLARATION = re.compile(r'\s+xmlns(?::\w+)?="[^"]*"')


def _semanticate(body: str) -> str:
    """Semanticate a French body fragment and return the new body content without namespace declarations."""
    xml = f'<html xmlns="{XHTML_NS}" xml:lang="fr"><head><title>T</title></head><body>{body}</body></html>'
    root = etree.fromstring(xml)
    semanticate_tree(root, path=Path("f.xhtml"))
    body_element = root.find(f"{{{XHTML_NS}}}body")
    assert body_element is not None
    out: str = etree.tostring(body_element, encoding="unicode")
    return _NS_DECLARATION.sub("", out).removeprefix("<body>").removesuffix("</body>")


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        # Req 5.1 to 5.3, 5.7: name titles and initialisms.
        ("<p>M. d\u2019Artagnan</p>", f"<p>{_TITLE}M.</abbr> d\u2019Artagnan</p>"),
        ("<p>Mme Bovary</p>", f"<p>{_TITLE}Mme</abbr> Bovary</p>"),
        ("<p>Mme. Bovary</p>", f"<p>{_TITLE}Mme.</abbr> Bovary</p>"),
        ("<p>Mmes Bovary</p>", f"<p>{_TITLE}Mmes</abbr> Bovary</p>"),
        ("<p>St-Jean</p>", "<p><abbr>St</abbr>-Jean</p>"),
        ("<p>N.B. ceci</p>", '<p><abbr epub:type="z3998:initialism">N.B.</abbr> ceci</p>'),
        ("<p>P.-S. ceci</p>", '<p><abbr epub:type="z3998:initialism">P.-S.</abbr> ceci</p>'),
        # Req 5.4 to 5.6: abbreviations.
        ("<p>Pain, etc. et vin</p>", "<p>Pain, <abbr>etc.</abbr> et vin</p>"),
        ("<p>Pain, etc.</p>", '<p>Pain, <abbr class="eoc">etc.</abbr></p>'),
        ("<p>Voir t. II</p>", f"<p>Voir <abbr>t.</abbr> {_ROMAN}II</span></p>"),
        ("<p>Voir p. 12</p>", "<p>Voir <abbr>p.</abbr> 12</p>"),
        ("<p>en 50 av. J.-C. et</p>", '<p>en 50 <abbr epub:type="se:era">av. J.-C.</abbr> et</p>'),
        # Req 6.1 to 6.3, 6.8: Roman numerals.
        ("<p>Louis XIV</p>", f"<p>Louis {_ROMAN}XIV</span></p>"),
        ("<p>Louis XIV.</p>", f"<p>Louis {_ROMAN}XIV</span>.</p>"),
        ("<p>Charles V</p>", f"<p>Charles {_ROMAN}V</span></p>"),
        ("<p>Louis LXIV</p>", f"<p>Louis {_ROMAN}LXIV</span></p>"),
        ("<p>le XIX<sup>e</sup> siècle</p>", f"<p>le {_ROMAN}XIX</span><sup>e</sup> siècle</p>"),
        ("<p>le X<sup>e</sup> siècle</p>", f"<p>le {_ROMAN}X</span><sup>e</sup> siècle</p>"),
        ("<p>François I<sup>er</sup></p>", f"<p>François {_ROMAN}I</span><sup>er</sup></p>"),
        # Req 7.1: metric units.
        ("<p>Il a fait 5 km à pied</p>", f"<p>Il a fait 5{_NBSP}<abbr>km</abbr> à pied</p>"),
        ("<p>Il a fait 5km à pied</p>", f"<p>Il a fait 5{_NBSP}<abbr>km</abbr> à pied</p>"),
    ],
)
def test_wrapped(body: str, expected: str) -> None:
    """Each matching clause produces the exact expected markup."""
    assert _semanticate(body) == expected


@pytest.mark.parametrize(
    "body",
    [
        # Req 5.1: ``M.`` after a name or an initial.
        "<p>Jean M. Dupont</p>",
        "<p>J. M. Dupont</p>",
        # Req 5.2, 5.3, 4.1, 4.2: wrong case, wrong boundary.
        "<p>Mme bovary</p>",
        "<p>CMme Bovary</p>",
        "<p>MME Bovary</p>",
        "<p>St jean</p>",
        # Req 5.4: ``etc.`` is case-sensitive and needs its dot.
        "<p>Pain, Etc. et vin</p>",
        "<p>Pain, etc et vin</p>",
        # Req 5.5: ``p.`` needs a number.
        "<p>la p. suivante</p>",
        "<p>av. notre ère</p>",
        # Req 6.4: single letters, non-numerals, exclusions.
        "<p>Les lettres I, C, D, L et M</p>",
        "<p>Louis IIII et VX</p>",
        "<p>Le CC et le MIX</p>",
        "<p>le MIX<sup>e</sup> siècle</p>",
        "<p>le C<sup>e</sup> siècle</p>",
        "<p>le XIX<sup>1</sup> siècle</p>",
        # Req 6.6: initials and obscured names.
        "<p>Monsieur X.Y. est venu</p>",
        "<p>Monsieur X\u2e3a est venu</p>",
        # Req 6.7: numeral directly followed by a letter.
        "<p>le XIXe siècle</p>",
        "<p>le XIX<em>e</em> siècle</p>",
        # Req 7.1, 7.6, 7.7: units that do not qualify.
        "<p>Il a fait 5 kms</p>",
        "<p>Il a fait 5 km-long</p>",
        "<p>Il a fait 5 KM</p>",
        "<p>Il a fait 5<b> km</b></p>",
        "<p>Il a fait 5 <b>km</b></p>",
        "<p>Il a fait 5<b>km</b></p>",
    ],
)
def test_unchanged(body: str) -> None:
    """Each leave-unchanged clause returns the input markup."""
    assert _semanticate(body) == body
