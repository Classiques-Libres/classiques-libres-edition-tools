# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.cleaner (markup property tests through ``format_markup``)."""

# pyright: reportPrivateUsage=false

from __future__ import annotations

import re
import string
import unicodedata
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.lib.cleaner import format_markup
from clet.lib.markup import _encode_href, _sort_class, _sort_epub_type

_WS = st.text(st.sampled_from(" \t\r\n"), max_size=3)
_TEXT_ALPHABET = 'abcXYZé \t\r\n\u00a0\u202f\u2009&<>"«»\u0301'
_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;"}
_ATTR_ESCAPES = {**_ESCAPES, '"': "&quot;"}
_TOKENS = st.text(string.ascii_letters + "-", min_size=1, max_size=4)
_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'


def _escape(text: str, table: dict[str, str] = _ESCAPES) -> str:
    """Escape text with a naive test-side writer.

    Args:
        text: Raw text.
        table: Character to entity mapping.

    Returns:
        The escaped text.
    """
    return "".join(table.get(char, char) for char in text)


_PLAIN_TEXT = st.text(_TEXT_ALPHABET, min_size=1, max_size=12).map(_escape)
_COMMENT = st.text("abc \n", max_size=8).map(lambda s: f"<!--{s}-->")


@st.composite
def _attributes(draw: st.DrawFn) -> str:
    """Draw a random attribute string for an element.

    Args:
        draw: Hypothesis draw function.

    Returns:
        Attributes with a leading space each, in random order.
    """
    parts: list[str] = []
    for name in ("class", "epub:type", "href", "id"):
        if draw(st.booleans()):
            value = draw(st.lists(_TOKENS, max_size=3).map(" ".join))
            if name == "href":
                value = draw(st.text(string.ascii_letters + " %é/", max_size=8))
            parts.append(f' {name}="{_escape(draw(_WS) + value + draw(_WS), _ATTR_ESCAPES)}"')
    return "".join(draw(st.permutations(parts)))


@st.composite
def _element(draw: st.DrawFn, children: st.SearchStrategy[str], tags: tuple[str, ...]) -> str:
    """Draw a serialized element holding children separated by random whitespace.

    Args:
        draw: Hypothesis draw function.
        children: Strategy of serialized child nodes.
        tags: Allowed tag names.

    Returns:
        The element as XML text.
    """
    tag = draw(st.sampled_from(tags))
    attrs = draw(_attributes())
    if tag == "br":
        return f"<br{attrs}/>" if draw(st.booleans()) else f"<br{attrs}></br>"
    kids = draw(st.lists(children, max_size=4))
    body = draw(_WS) + "".join(kid + draw(_WS) for kid in kids)
    return f"<{tag}{attrs}>{body}</{tag}>"


_PROTECTED = st.sampled_from("\u00a0\u202f\u2009")


@st.composite
def _protected_snippet(draw: st.DrawFn) -> str:
    """Draw an element with a Protected_Space directly next to a start tag or an end tag.

    Args:
        draw: Hypothesis draw function.

    Returns:
        Serialized markup with a Protected_Space adjacent to at least one tag.
    """
    space = draw(_PROTECTED)
    return draw(
        st.sampled_from(
            [
                f"<p>{space}<i>a</i></p>",
                f"<p><i>a</i>{space}b</p>",
                f"<p>a{space}<em>b</em></p>",
                f"<p><span>a{space}</span>b</p>",
                f"<p>a <i>{space}b</i></p>",
            ]
        )
    )


def xhtml_documents(*, allow_pre: bool = True, force_protected: bool = False) -> st.SearchStrategy[str]:
    """Build the shared strategy of XHTML documents for the markup property tests.

    Args:
        allow_pre: Whether `pre` elements may appear.
        force_protected: Whether each document holds a Protected_Space directly next to a start or end tag.

    Returns:
        A strategy of XHTML documents written by a naive serializer.
    """
    tags = ("section", "div", "p", "i", "em", "span", "br") + (("pre",) if allow_pre else ())
    nodes = st.recursive(
        st.one_of(_PLAIN_TEXT, _COMMENT),
        lambda children: st.one_of(children, _element(children, tags)),
        max_leaves=15,
    )
    kids: st.SearchStrategy[list[str]] = st.lists(nodes, max_size=4)
    if force_protected:

        def insert(before: list[str], snippet: str, after: list[str]) -> list[str]:
            return [*before, snippet, *after]

        kids = st.builds(insert, kids, _protected_snippet(), kids)
    return kids.map(lambda items: f"<html {_NS}><body>{'\n'.join(items)}</body></html>")


# Property: Markup idempotence
@given(xhtml_documents())
@settings(max_examples=100)
def test_markup_idempotence(document: str) -> None:
    """Checks that formatting already formatted XHTML changes nothing (idempotence).

    Args:
        document: Generated XHTML document.
    """
    path = Path("a.xhtml")
    once = format_markup(document, path=path)
    assert format_markup(once, path=path) == once


def _text_content(markup: str) -> str:
    """Compute the text content of markup: text and tails only, entities resolved, whitespace collapsed.

    Args:
        markup: XHTML text.

    Returns:
        Text and tails in document order, NFC, XML_Whitespace around each `br` removed, runs collapsed, stripped.
    """
    parts: list[str] = []

    def walk(node: etree._Element) -> None:  # pyright: ignore[reportPrivateUsage]
        if not isinstance(node, etree._Comment | etree._ProcessingInstruction):
            if etree.QName(node).localname == "br":
                parts.append("\0")
            else:
                parts.append(node.text or "")
                for kid in node:
                    walk(kid)
        parts.append(node.tail or "")

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    walk(etree.fromstring(markup.encode(), parser))
    joined = re.sub(r"[ \t\r\n]*\0[ \t\r\n]*", "", "".join(parts))
    return re.sub(r"[ \t\r\n]+", " ", unicodedata.normalize("NFC", joined)).strip(" ")


# Property: Content invariant with protected spaces next to tags
@given(xhtml_documents(allow_pre=False, force_protected=True))
@settings(max_examples=100)
def test_content_invariant(document: str) -> None:
    """Checks that text content is preserved, including protected spaces next to tags.

    Args:
        document: Generated XHTML document without `pre`, with a Protected_Space next to a tag.
    """
    output = format_markup(document, path=Path("a.xhtml"))
    assert _text_content(output) == _text_content(document)


def _pre_texts(markup: str) -> list[str]:
    """Collect the NFC text content (comments excluded) of every `pre` element.

    Args:
        markup: XHTML text.

    Returns:
        One string per `pre`, in document order.
    """

    def text(node: etree._Element) -> str:  # pyright: ignore[reportPrivateUsage]
        out = [node.text or ""]
        for kid in node:
            if not isinstance(kid, etree._Comment | etree._ProcessingInstruction):
                out.append(text(kid))
            out.append(kid.tail or "")
        return "".join(out)

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    root = etree.fromstring(markup.encode(), parser)
    return [unicodedata.normalize("NFC", text(el)) for el in root.iter("{*}pre")]


# Property: Preserved text and Protected_Space sequence
@given(xhtml_documents(allow_pre=True))
@settings(max_examples=100)
def test_preserved_text_and_protected_spaces(document: str) -> None:
    """Checks that preserved elements and protected-space sequences survive formatting unchanged.

    Args:
        document: Generated XHTML document, possibly holding `pre` elements.
    """
    output = format_markup(document, path=Path("a.xhtml"))
    assert re.sub(r"[ \t\r\n]+", "", _text_content(output)) == re.sub(r"[ \t\r\n]+", "", _text_content(document))
    assert _pre_texts(output) == _pre_texts(document)


def _structure(markup: str) -> object:
    """Describe the tree of markup after the allowed changes (trimming, href, NFC, entities, case, tokens).

    Args:
        markup: XHTML text.

    Returns:
        A nested tuple of names, namespace URIs, normalized attributes, comments and PIs, in document order.
    """

    def attribute(name: str, value: str) -> tuple[str, str]:
        local = etree.QName(name).localname
        value = unicodedata.normalize("NFC", value).strip(" \t\r\n")
        if local == "href":
            value = _encode_href(value)
        elif name == "class":
            value = _sort_class(value)
        elif local == "type":
            value = _sort_epub_type(value)
        return name, value

    def describe(node: etree._Element) -> object:  # pyright: ignore[reportPrivateUsage]
        if isinstance(node, etree._Comment):
            return ("comment", unicodedata.normalize("NFC", node.text or ""))
        if isinstance(node, etree._ProcessingInstruction):
            return ("pi", node.target, unicodedata.normalize("NFC", node.text or ""))
        qname = etree.QName(node)
        attrs = sorted(attribute(str(k), str(v)) for k, v in node.attrib.items())
        return (qname.namespace, qname.localname.lower(), attrs, [describe(kid) for kid in node])

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    return describe(etree.fromstring(markup.encode(), parser))


# Property: Structure invariant and output format
@given(xhtml_documents())
@settings(max_examples=100)
def test_structure_invariant_and_output_format(document: str) -> None:
    """Checks that the tree structure is kept and the output ends with one LF, with no CR and no BOM.

    Args:
        document: Generated XHTML document.
    """
    output = format_markup(document, path=Path("a.xhtml"))
    assert output.startswith('<?xml version="1.0" encoding="utf-8"?>\n')
    assert output.endswith("\n")
    assert not output.endswith("\n\n")
    assert "\r" not in output
    assert not output.startswith("\ufeff")
    assert _structure(output) == _structure(document)
