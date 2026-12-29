# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Example tests for clet.lib.typographer."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest
from lxml import etree

from clet.lib.cleaner import normalize_tree, parse_markup
from clet.lib.typographer import typogrify_tree

_NBSP = "\u00a0"
_NNBSP = "\u202f"
_PATH = Path("chapter.xhtml")
_INNER = re.compile(r'<p id="t">(.*)</p>', re.DOTALL)


def _document(inner: str, root_attrs: str = 'xml:lang="fr"') -> str:
    """Wrap a paragraph body in a minimal XHTML document."""
    return f'<html xmlns="http://www.w3.org/1999/xhtml" {root_attrs}><body><p id="t">{inner}</p></body></html>'


def _run(inner: str, *, root_attrs: str = 'xml:lang="fr"', quotes: bool = True) -> tuple[bool, str]:
    """Typogrify a paragraph body and return the changed flag and the new body."""
    tree = parse_markup(_PATH, _document(inner, root_attrs))
    normalize_tree(tree, _PATH)
    changed = typogrify_tree(tree.getroot(), path=_PATH, quotes=quotes)
    out = etree.tostring(tree.getroot(), encoding="unicode")
    match = _INNER.search(out)
    assert match
    return changed, match[1]


def _body(inner: str, *, root_attrs: str = 'xml:lang="fr"', quotes: bool = True) -> str:
    """Return only the new paragraph body."""
    return _run(inner, root_attrs=root_attrs, quotes=quotes)[1]


def test_space_goes_to_the_node_of_the_punctuation() -> None:
    """A space inserted before ``:`` lands in the tail that holds the colon."""
    assert _body("Un <i>texte</i>:") == f"Un <i>texte</i>{_NBSP}:"


def test_guillemets_around_an_element() -> None:
    """Spaces follow their guillemet, on either side of the element."""
    assert _body("«<i>texte</i>»") == f"«{_NNBSP}<i>texte</i>{_NNBSP}»"


def test_space_run_across_nodes_is_replaced_in_the_first_node() -> None:
    """A run of spaces split over two nodes collapses into one narrow space."""
    assert _body("<i>texte </i> ;") == f"<i>texte{_NNBSP}</i>;"


def test_code_boundary_is_not_touched() -> None:
    """Quotes inside ``code`` stay straight and do not count for the pairing."""
    assert _body('"a <code>"</code> b"') == f'«{_NNBSP}a <code>"</code> b{_NNBSP}»'


def test_sup_in_text_and_tail() -> None:
    """An ordinal becomes ``sup`` whether it sits in a text or a tail node."""
    assert _body("le 1er") == "le 1<sup>er</sup>"
    assert _body("<i>x</i> le 2e fois") == "<i>x</i> le 2<sup>e</sup> fois"
    assert _body("<i>x</i> le 2e") == "<i>x</i> le 2<sup>e</sup>"


def test_existing_sup_is_kept() -> None:
    """An ordinal already in ``sup`` is not touched."""
    changed, body = _run("le 1<sup>er</sup>")
    assert (changed, body) == (False, "le 1<sup>er</sup>")


def test_ordinal_split_over_two_nodes_is_kept() -> None:
    """An ordinal spanning two text nodes is left alone."""
    assert _body("le <i>1</i>er") == "le <i>1</i>er"


def test_alt_is_typogrified_without_elements() -> None:
    """``alt`` gets the typography but no ``sup``; ``-n`` keeps straight quotes."""
    doc = (
        '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="fr"><body>'
        '<img alt="Le 1er : &quot;x&quot;" src="a.png"/></body></html>'
    )
    tree = parse_markup(_PATH, doc)
    assert typogrify_tree(tree.getroot(), path=_PATH, quotes=True)
    img = tree.getroot()[0][0]
    assert img.get("alt") == f"Le 1er{_NBSP}: «{_NNBSP}x{_NNBSP}»"

    tree = parse_markup(_PATH, doc)
    assert typogrify_tree(tree.getroot(), path=_PATH, quotes=False)
    assert tree.getroot()[0][0].get("alt") == f'Le 1er{_NBSP}: "x"'


def test_protected_url_and_foreign_text_unchanged() -> None:
    """``code``, URL tokens and a ``de`` passage keep their text."""
    text = 'Voir <code>a ;b</code> http://a.fr/x;y! <span lang="de">« Ja ! »</span> ok !'
    assert _body(text) == (f'Voir <code>a ;b</code> http://a.fr/x;y! <span lang="de">« Ja ! »</span> ok{_NNBSP}!')


def test_dialogue_dash_after_br() -> None:
    """A dash at the start of a line after ``br`` becomes a dialogue dash."""
    assert _body("a<br/>- b") == f"a<br/>—{_NBSP}b"


@pytest.mark.parametrize("attrs", ["", 'lang=""', 'xml:lang=" "'])
def test_root_without_language_warns_and_skips(attrs: str, caplog: pytest.LogCaptureFixture) -> None:
    """A root with no or blank language logs one warning and changes nothing."""
    with caplog.at_level(logging.WARNING):
        changed, body = _run("a ;", root_attrs=attrs)
    assert (changed, body) == (False, "a ;")
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    assert "chapter.xhtml" in caplog.records[0].getMessage()


def test_conflicting_languages_warn_and_use_xml_lang(caplog: pytest.LogCaptureFixture) -> None:
    """``xml:lang`` wins over a different ``lang`` and a warning is logged."""
    with caplog.at_level(logging.WARNING):
        body = _body("a ;", root_attrs='xml:lang="fr" lang="en"')
    assert body == f"a{_NNBSP};"
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    assert "xml:lang" in caplog.records[0].getMessage()
