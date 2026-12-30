# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
# ruff: noqa: RUF001  (the typographic characters under test are deliberate)
"""Exact-string tests for the French Rule_Set, edge cases included."""

from __future__ import annotations

import pytest

from clet.lib.typography.french import typogrify
from clet.lib.typography.tracked import TrackedText

N = "\u202f"  # NNBSP
B = "\u00a0"  # NBSP


def _run(tracked: TrackedText, *, paragraph: bool = False, quotes: bool = True) -> tuple[str, bool]:
    """Apply the French rules and render inserted ``sup`` text as ``<sup>...</sup>``."""
    tracked.active = "fr"
    odd = typogrify(tracked, quotes=quotes, elements=True, paragraph=paragraph)
    out: list[str] = []
    in_sup = False
    for char, meta in zip(tracked.text, tracked.meta, strict=True):
        if meta.sup != in_sup:
            out.append("<sup>" if meta.sup else "</sup>")
            in_sup = meta.sup
        out.append(char)
    if in_sup:
        out.append("</sup>")
    return "".join(out), odd


def _fr(text: str, *, paragraph: bool = False, quotes: bool = True) -> str:
    """Return the French typography of a one-node text."""
    return _run(TrackedText.from_string(text, "fr"), paragraph=paragraph, quotes=quotes)[0]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        # a space run before ; ! ? becomes one NNBSP
        ("Quoi ; non", f"Quoi{N}; non"),
        ("Quoi  !", f"Quoi{N}!"),
        (f"Quoi{B}?", f"Quoi{N}?"),
        # a missing space is inserted after letter, digit, » ) ] … ”
        ("Oui!", f"Oui{N}!"),
        ("En 1914?", f"En 1914{N}?"),
        ("(a)!", f"(a){N}!"),
        ("[a];", f"[a]{N};"),
        ("fin…?", f"fin…{N}?"),
        ("“a”!", f"“a”{N}!"),
        # !/? after !/? are glued
        ("Quoi ?!", f"Quoi{N}?!"),
        ("Quoi? !", f"Quoi{N}?!"),
        # colon: one NBSP
        ("Voici : tout", f"Voici{B}: tout"),
        ("Voici: tout", f"Voici{B}: tout"),
        (f"Voici{N}: tout", f"Voici{B}: tout"),
        ("(a):", f"(a){B}:"),
        # colon between digits untouched
        ("à 10:30", "à 10:30"),
        # guillemets
        ("« bonjour", f"«{N}bonjour"),
        ("«bonjour", f"«{N}bonjour"),
        ("bonjour »", f"bonjour{N}»"),
        ("bonjour»", f"bonjour{N}»"),
        # no space before , . …
        ("mot , puis 3 .", "mot, puis 3."),
        ("mot …", "mot…"),
        # brackets untouched
        ("( x )", "( x )"),
        ("[ x ]", "[ x ]"),
        # edge cases
        ("; fin", "; fin"),
        ("!", "!"),
        (": a", ": a"),
        ("» a", "» a"),
        ("texte «", "texte «"),
        ("texte « ", "texte « "),
        ("+;", "+;"),
    ],
)
def test_spaces(source: str, expected: str) -> None:
    """French spacing around punctuation, guillemets and colons."""
    assert _fr(source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        # straight quotes become guillemets
        ('Il dit "oui" ici', f"Il dit «{N}oui{N}» ici"),
        ('Il dit "  oui  " ici', f"Il dit «{N}oui{N}» ici"),
        # nested quotes inside « »
        ('« Il dit "oui" ici »', f"«{N}Il dit “oui” ici{N}»"),
        ('« Il dit " oui " ici »', f"«{N}Il dit “oui” ici{N}»"),
        # apostrophe between two letters only
        ("l'ami", "l’ami"),
        ("dit 'oui'", "dit 'oui'"),
        # ellipsis
        ("Alors... non", "Alors… non"),
        ("mot ...", "mot…"),
        # etc.
        ("pommes, etc...", "pommes, etc."),
        ("pommes, etc…", "pommes, etc."),
        ("pommes, etc. …", "pommes, etc."),
        ("pommes, etc. ...", "pommes, etc."),
        ("pommes, etc....", "pommes, etc."),
        ("pommes, etc.", "pommes, etc."),
        ("etcetera...", "etcetera…"),
        # other dot runs untouched
        ("a..b", "a..b"),
        ("a.... b", "a.... b"),
        ("a..... b", "a..... b"),
    ],
)
def test_quotes_apostrophe_ellipsis(source: str, expected: str) -> None:
    """Guillemets, nested quotes, apostrophes, ellipsis and ``etc.``."""
    assert _fr(source) == expected


def test_odd_quotes_left_unchanged_and_reported() -> None:
    """An odd count keeps every straight quote and is reported."""
    out, odd = _run(TrackedText.from_string('Il dit "oui ici', "fr"))
    assert (out, odd) == ('Il dit "oui ici', True)
    assert _run(TrackedText.from_string('Il dit "oui" ici', "fr"))[1] is False


def test_no_quotes_flag() -> None:
    """With quotes disabled, quotes stay straight, no report, other rules still apply."""
    out, odd = _run(TrackedText.from_string('a "b" l\'ami !', "fr"), quotes=False)
    assert (out, odd) == (f'a "b" l\'ami{N}!', False)
    assert _run(TrackedText.from_string('a "b', "fr"), quotes=False)[1] is False


@pytest.mark.parametrize(
    ("source", "expected", "paragraph"),
    [
        # dialogue dash at paragraph start, longest first
        ("- Bonjour", f"—{B}Bonjour", True),
        ("-Bonjour", f"—{B}Bonjour", True),
        ("-- Bonjour", f"—{B}Bonjour", True),
        ("--- Bonjour", f"—{B}Bonjour", True),
        ("– Bonjour", f"—{B}Bonjour", True),
        ("― Bonjour", f"—{B}Bonjour", True),
        (f"—{B}Bonjour", f"—{B}Bonjour", True),
        # negative number
        ("-5 degrés", "-5 degrés", True),
        # opening and closing incises
        ("Il dit -- oui -- puis", f"Il dit –{B}oui{B}– puis", False),
        ("Il dit--oui--puis", f"Il dit –{B}oui{B}– puis", False),
        ("Il dit - oui - puis", f"Il dit –{B}oui{B}– puis", False),
        ("Il dit --- oui --- puis", f"Il dit –{B}oui{B}– puis", False),
        # closing before punctuation or end
        ("Il dit -- oui -- .", f"Il dit –{B}oui{B}–.", False),
        ("Fin – !", f"Fin{B}–!", False),
        # closing before »
        ("« Il dit -- oui -- »", f"«{N}Il dit –{B}oui{B}–{N}»", False),
        # existing en dash counts as incise
        ("Il dit – oui – puis", f"Il dit –{B}oui{B}– puis", False),
        ("Il dit – oui –", f"Il dit –{B}oui{B}–", False),
        # an en dash after « is an incise, as the NNBSP added after « makes it one on a second pass
        ("«–;mot--mot", f"«{N}–;mot{B}– mot", False),
        # other dashes unchanged
        ("porte-monnaie dix-sept 1-2", "porte-monnaie dix-sept 1-2", False),
        ("1914–1918", "1914–1918", False),
        ("Il dit — oui", "Il dit — oui", False),
        ("Texte — suite", "Texte — suite", True),
        # dialogue dash needs a paragraph
        ("- Bonjour", "- Bonjour", False),
    ],
)
def test_dashes(source: str, expected: str, paragraph: bool) -> None:
    """French dialogue, incise and range dashes."""
    assert _fr(source, paragraph=paragraph) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        # 1st ordinals (er, re)
        ("la 1ère fois", "la 1<sup>re</sup> fois"),
        ("la 1ere fois", "la 1<sup>re</sup> fois"),
        ("la 1re fois", "la 1<sup>re</sup> fois"),
        ("le 1er mai", "le 1<sup>er</sup> mai"),
        ("les 1ères", "les 1ères"),
        # 2nd to Nth ordinals (e)
        ("le 2ème", "le 2<sup>e</sup>"),
        ("le 3eme.", "le 3<sup>e</sup>."),
        ("le 4ième", "le 4<sup>e</sup>"),
        ("le 5e jour", "le 5<sup>e</sup> jour"),
        ("XIXe siècle", "XIX<sup>e</sup> siècle"),
        ("XXIème siècle", "XXI<sup>e</sup> siècle"),
        ("les 2èmes", "les 2èmes"),
        ("Ie", "Ie"),
        # Roman Ier
        ("Napoléon Ier", "Napoléon I<sup>er</sup>"),
        ("Ierre", "Ierre"),
        # N° becomes N<sup>o</sup>
        ("N° 5", f"N<sup>o</sup>{B}5"),
        ("n°5", f"n<sup>o</sup>{B}5"),
        ("Nº 5", f"N<sup>o</sup>{B}5"),
        ("nº 5", f"n<sup>o</sup>{B}5"),
        ("N° x", "N° x"),
        ("N°", "N°"),
        # Mr becomes M.
        ("Mr Dupont", "M. Dupont"),
        ("Mr. Dupont", "M. Dupont"),
        ("Amr Dupont", "Amr Dupont"),
        # Mr after the space steps (needed for idempotence)
        ("«Mr.»", f"«{N}M.{N}»"),
        ("Mr;", f"M.{N};"),
        ("Mr ,", "M. ,"),
        # abbreviations lose the final dot
        ("Mme. Dupont", "Mme Dupont"),
        ("Mlle. Durand", "Mlle Durand"),
        ("Mgr. Dupont", "Mgr Dupont"),
        ("Dr. Martin", "Dr Martin"),
        ("Mme. dupont", "Mme. dupont"),
    ],
)
def test_ordinals_and_abbreviations(source: str, expected: str) -> None:
    """Ordinals, ``N°`` and abbreviations."""
    assert _fr(source) == expected


def test_ordinal_split_across_nodes_unchanged() -> None:
    """Number and suffix in different text nodes get no sup."""
    tracked = TrackedText.from_parts([("1", 0, "fr"), ("er", 1, "fr")])
    assert _run(tracked)[0] == "1er"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        # ligature in a word
        ("chef-d'oeuvre", "chef-d’œuvre"),
        ("Un coeur, un oeil, des soeurs", "Un cœur, un œil, des sœurs"),
        ("ex aequo", "ex æquo"),
        # ligature keeps case
        ("Oeuvre", "Œuvre"),
        ("OEUVRE", "ŒUVRE"),
        ("oeuvre", "œuvre"),
        # ligature left alone
        ("coexister moelle poète Noël", "coexister moelle poète Noël"),
        ("œuvre", "œuvre"),
        ("aequo", "aequo"),
    ],
)
def test_ligatures(source: str, expected: str) -> None:
    """Ligatures (``oe``, ``ae``) in words, keeping exceptions."""
    assert _fr(source) == expected
