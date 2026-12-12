# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.html_cleaner (properties 13, 18, 19 of the create-draft design)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.errors import ImporterError
from clet.lib.html_cleaner import clean_wikisource, parse_html, plain_text_to_paragraphs, to_xhtml
from clet.lib.xml_io import XHTML_NS, parse_xml

SETTINGS = settings(max_examples=100, deadline=None)

words = st.text(alphabet=st.characters(min_codepoint=ord("a"), max_codepoint=ord("z")), min_size=1, max_size=8)
paragraph_texts = st.lists(words, min_size=1, max_size=6).map(" ".join)
separators = st.sampled_from(["\n\n", "\n \n", "\n\n\n", "\r\n\r\n"])
noise_markup = st.sampled_from(
    [
        '<span class="mw-editsection">edit</span>',
        '<div class="navbox">nav</div>',
        '<div class="foo toc bar">toc</div>',
        '<div id="toc">toc</div>',
        "<script>var x = 1;</script>",
    ]
)


def _convert(html: str) -> list[etree._Element]:  # pyright: ignore[reportPrivateUsage]
    """Parse, clean and convert an HTML snippet."""
    root = parse_html(html.encode("utf-8"))
    clean_wikisource(root)
    return to_xhtml(root, "en")


# Feature: create-draft-command, Property 18: Plain-text fallback
@SETTINGS
@given(texts=st.lists(paragraph_texts, min_size=1, max_size=6), seps=st.lists(separators, min_size=6, max_size=6))
def test_plain_text_fallback(texts: list[str], seps: list[str]) -> None:
    """N blank-line-separated paragraphs give N ``p`` elements with the same text (Requirement 5.3)."""
    text = "".join(t + s for t, s in zip(texts, seps, strict=False))
    result = plain_text_to_paragraphs(text, "en")
    assert [p.tag for p in result] == [f"{{{XHTML_NS}}}p"] * len(texts)
    assert [p.text for p in result] == texts


# Feature: create-draft-command, Property 19: Noise removal
@SETTINGS
@given(noise=st.lists(noise_markup, min_size=1, max_size=5), real=paragraph_texts)
def test_noise_removed_real_elements_remain(noise: list[str], real: str) -> None:
    """Edit sections, navboxes, tables of contents and scripts go; real elements stay (Requirement 4.5)."""
    html = f"<html><body>{''.join(noise)}<p>{real}</p><h2>{real}</h2></body></html>"
    result = _convert(html)
    assert [e.tag for e in result] == [f"{{{XHTML_NS}}}p", f"{{{XHTML_NS}}}h2"]
    assert [e.text for e in result] == [real, real]


# Feature: create-draft-command, Property 13: Round trip (imported content)
@SETTINGS
@given(texts=st.lists(paragraph_texts, min_size=1, max_size=5))
def test_imported_content_round_trip(texts: list[str]) -> None:
    """Imported XHTML serializes, parses and re-serializes to identical bytes (Requirements 4.3, 5.2)."""
    html = "<html><body>" + "".join(f"<div><p>{t} &amp; <i>{t}</i></p></div>" for t in texts) + "</body></html>"
    holder = etree.Element(f"{{{XHTML_NS}}}body")
    holder.extend(_convert(html))
    first = etree.tostring(holder, xml_declaration=True, encoding="utf-8")
    second = etree.tostring(parse_xml(first), xml_declaration=True, encoding="utf-8")
    assert first == second


def test_malformed_html_becomes_well_formed() -> None:
    """Unclosed tags and a stray ``&`` yield XHTML that serializes and parses back (Requirements 4.3, 5.2)."""
    result = _convert("<html><body><p>Fish & chips<p>Second <b>bold<div>after</body>")
    holder = etree.Element(f"{{{XHTML_NS}}}body")
    holder.extend(result)
    reparsed = parse_xml(etree.tostring(holder))
    assert "& chips" in etree.tostring(reparsed, method="text", encoding="unicode")
    assert reparsed.find(f".//{{{XHTML_NS}}}b") is not None


def test_disallowed_content_and_attributes_dropped() -> None:
    """Images, forms and non-whitelisted attributes are removed."""
    result = _convert('<body><p onclick="x" class="c">a<img src="i.png"/><input/></p></body>')
    assert len(result) == 1
    assert dict(result[0].attrib) == {"class": "c"}
    assert len(result[0]) == 0


def test_non_utf8_rejected() -> None:
    """Bytes that are not valid UTF-8 raise ImporterError."""
    with pytest.raises(ImporterError):
        parse_html(b"<p>\xff</p>")
