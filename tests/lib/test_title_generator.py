# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Example tests for clet.lib.title_generator."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from lxml import etree

from clet.errors import BuildError
from clet.lib.title_generator import generate_title, separator, set_title, title_elements

if TYPE_CHECKING:
    from clet.lib.xml_io import Element

_PATH = Path("chapter-1.xhtml")
_NBSP = "\u00a0"


def _doc(body: str, lang: str | None = "fr", head: str = "<title>x</title>") -> Element:
    """Parse a document with the given language, head and body."""
    attr = f' xml:lang="{lang}"' if lang is not None else ""
    xml = (
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
        f"{attr}><head>{head}</head><body>{body}</body></html>"
    )
    return etree.fromstring(xml.encode("utf-8"))


def _title(body: str, lang: str | None = "fr") -> str:
    """Return the title generated for a body."""
    return generate_title(_doc(body, lang), path=_PATH)


def test_titlepage_fr_and_en() -> None:
    """Req 4.1: the titlepage string follows the book language."""
    body = '<section epub:type="titlepage"><h1>Ignored</h1></section>'
    assert _title(body, "fr") == "Page de titre"
    assert _title(body, "en") == "Titlepage"


def test_fallback_to_english_for_unknown_or_missing_language() -> None:
    """Req 15.2: no table or no language gives the English strings."""
    body = '<section epub:type="titlepage"/>'
    assert _title(body, "de") == "Titlepage"
    assert _title(body, None) == "Titlepage"


def test_hgroup_title_and_subtitle_fr_separator() -> None:
    """Req 4.7, 15.4: French separator has an NBSP before the colon."""
    body = '<section epub:type="chapter"><hgroup><h2>Un</h2><p epub:type="subtitle">Deux</p></hgroup></section>'
    assert _title(body, "fr") == f"Un{_NBSP}: Deux"
    assert _title(body, "en") == "Un: Deux"
    assert separator("fr") == f"{_NBSP}: "
    assert separator("en") == ": "


def test_hgroup_subtitle_discarded_for_halftitlepage() -> None:
    """Req 4.5: a halftitlepage drops subtitles."""
    body = '<section epub:type="halftitlepage"><hgroup><h2>Un</h2><p epub:type="subtitle">Deux</p></hgroup></section>'
    assert _title(body) == "Un"


def test_hgroup_subtitle_discarded_when_first_child_is_title() -> None:
    """Req 4.6: a first child with the title token drops subtitles."""
    body = (
        '<section epub:type="chapter"><hgroup><h2 epub:type="title">Un</h2>'
        '<p epub:type="subtitle">Deux</p></hgroup></section>'
    )
    assert _title(body) == "Un"


def test_hgroup_subtitle_kept_in_part() -> None:
    """Req 4.5, 4.6: part, division and volume keep their subtitle."""
    body = (
        '<section epub:type="part halftitlepage"><hgroup><h2 epub:type="title">Un</h2>'
        '<p epub:type="subtitle">Deux</p></hgroup></section>'
    )
    assert _title(body, "en") == "Un: Deux"


def test_hgroup_noteref_removed_and_tail_kept() -> None:
    """Req 4.3: noteref descendants disappear, their tail text stays."""
    body = (
        '<section epub:type="chapter"><hgroup><h2>Un<a epub:type="noteref" href="#n">1</a> bis</h2></hgroup></section>'
    )
    assert _title(body) == "Un bis"


def test_hgroup_without_section_raises() -> None:
    """Req 4.4: an hgroup under a nav has no ancestor section."""
    with pytest.raises(BuildError):
        _title("<nav><hgroup><h2>Un</h2></hgroup></nav>")


def test_hgroup_without_child_raises() -> None:
    """Req 4.8: an empty hgroup is an error."""
    with pytest.raises(BuildError):
        _title("<section><hgroup/></section>")


def test_hgroup_with_own_heading_ancestor_is_not_title() -> None:
    """Req 4.2: an hgroup below an ancestor with its own heading is skipped, so the first heading wins."""
    body = "<section><h2>Haut</h2><div><hgroup><h3>Bas</h3></hgroup></div></section>"
    assert _title(body) == "Haut"


def test_first_heading_without_hgroup() -> None:
    """Req 4.9: first h1-h6 of the root section, noteref removed."""
    body = '<section><h2>Un<a epub:type="noteref" href="#n">1</a></h2><h3>Deux</h3></section>'
    assert _title(body) == "Un"


def test_lone_section_frontispiece_and_types() -> None:
    """Req 4.10, 4.11: the token of a lone section gives the title from the table."""
    assert _title('<section epub:type="z3998:frontispiece"><img/></section>', "fr") == "Frontispice"
    assert _title('<section epub:type="z3998:frontispiece"><img/></section>', "en") == "Frontispiece"
    assert _title('<section epub:type="preface"><p>t</p></section>'.replace("<p>t</p>", ""), "fr") == "Préface"
    assert _title('<section epub:type="preface"/>', "en") == "Preface"


def test_type_token_without_table_entry() -> None:
    """Req 4.11: unknown token is title-cased by word in English, first letter only otherwise."""
    body = '<section epub:type="foo-bar"/>'
    assert _title(body, "en") == "Foo Bar"
    assert _title(body, "fr") == "Foo bar"


def test_type_token_skips_prefixed_tokens() -> None:
    """Req 4.10: the first token without a colon is used."""
    assert _title('<section epub:type="z3998:novel dedication"/>', "fr") == "Dédicace"


def test_no_title_returns_empty() -> None:
    """Req 4.12: nothing matches, empty string."""
    assert _title("<div><p>x</p></div>") == ""
    assert _title('<section epub:type="z3998:novel"/>') == ""
    assert _title("<section/>") == ""


def test_normalization() -> None:
    """Req 4.13: whitespace collapsed, word joiner removed, NBSP kept only for French."""
    body = f"<section><h2>\n  Un\u2060{_NBSP}deux \t trois  </h2></section>"
    assert _title(body, "en") == "Un deux trois"
    assert _title(body, "fr") == f"Un{_NBSP}deux trois"


def test_title_elements_and_missing_title() -> None:
    """Req 4.14: title_elements lists head/title only; none when absent."""
    root = _doc("<p/>", head="<title>a</title><title>b</title>")
    assert [t.text for t in title_elements(root)] == ["a", "b"]
    assert title_elements(_doc("<p/>", head="")) == []


def test_set_title_replaces_text_and_removes_children() -> None:
    """Req 5.1: every title gets the text, children removed."""
    root = _doc("<p/>", head="<title>old <i>x</i></title><title>other</title>")
    assert set_title(root, "New") is True
    assert [(t.text, len(t)) for t in title_elements(root)] == [("New", 0), ("New", 0)]


def test_set_title_unchanged() -> None:
    """Req 5.4: an equal title changes nothing."""
    root = _doc("<p/>", head="<title>Same</title>")
    assert set_title(root, "Same") is False
    assert set_title(_doc("<p/>", head=""), "Same") is False
