# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property tests for clet.lib.typographer (shared strategies for Properties 1 to 5)."""

from __future__ import annotations

import copy
import re
import unicodedata
from pathlib import Path
from typing import cast

from hypothesis import example, given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.lib.markup import normalize_tree, parse_markup
from clet.lib.markup_writer import format_tree
from clet.lib.typographer import typogrify_tree

PATH = Path("chapter.xhtml")

_ATOMS = [
    "mot", "Noël", "chef-d'oeuvre", "cœur", "oeuvre", "coeur", "soeur", "boeuf", "oeil", "Oedipe", "ex aequo",
    "1er", "1ère", "2e", "3èmes", "XIVe", "Ier", "N°5", "Mr.", "Mme.", "Dr.", "etc.", "10:30", "1914-1918", "-5",
    ";", "!", "?", ":", ",", ".", "...", "…", "(", ")", '"', "'", "«", "»", "“", "”", "-", "--", "---",
    "\u2013", "\u2014", " ", "  ", "\u00a0", "\u202f", "\n",
]  # fmt: skip

_text = st.lists(st.sampled_from(_ATOMS), max_size=8).map("".join)
_TAGS = ("i", "em", "span", "b")


def _inline(children: st.SearchStrategy[str]) -> st.SearchStrategy[str]:
    """Wrap generated content in an inline element, or emit a ``br``."""
    return st.one_of(
        st.tuples(st.sampled_from(_TAGS), children).map(lambda tc: f"<{tc[0]}>{tc[1]}</{tc[0]}>"),
        st.just("<br/>"),
    )


_content = st.recursive(
    _text,
    lambda inner: st.lists(st.one_of(_text, _inline(inner)), max_size=4).map("".join),
    max_leaves=8,
)

french_paragraph_bodies = _content
"""Mixed-content bodies of a French ``p`` (inline tags, ``br``, punctuation, quotes, dashes, ordinals, ligatures)."""


def document(body: str, lang: str = "fr") -> str:
    """Wrap a paragraph body in a minimal XHTML document."""
    return f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}"><body><p>{body}</p></body></html>'


# Feature: typogrify-command, Property 1: Idempotence
@settings(max_examples=200, deadline=None)
@given(body=french_paragraph_bodies, quotes=st.booleans())
@example(body="etc. ...", quotes=False)
@example(body="«\u2013;mot--mot", quotes=False)
def test_idempotence(body: str, quotes: bool) -> None:
    """A second pass over the first pass's tree changes nothing."""
    tree = parse_markup(PATH, document(body))
    normalize_tree(tree, PATH)
    typogrify_tree(tree.getroot(), path=PATH, quotes=quotes)
    first = format_tree(tree, path=PATH)
    typogrify_tree(tree.getroot(), path=PATH, quotes=quotes)
    assert format_tree(tree, path=PATH) == first


_SUFFIXES = re.compile(
    r"(?<![^\W_])(\d+|[IVXLCDM]{2,})(?:ère|ere|re|er|ième|ieme|ème|eme|e)(?![^\W\d_])|(?<![^\W_])Ier(?![^\W_])"
)
_LIGATURE_FORMS = str.maketrans({"œ": "oe", "Œ": "Oe", "æ": "ae", "Æ": "Ae"})


def _letters(text: str, *, source: bool) -> str:
    """Letters and digits of ``text`` with the allowed rewrites (ligatures, suffixes, N°, Mr) neutralized."""
    # Every standalone ``Mr`` reads as ``M`` on both sides: whether Req 7.5 fires depends on the Space_Run that
    # later steps may add (``"Mr."`` becomes ``«\u202fM.\u202f»``, ``Mr--mot`` becomes ``M. \u2013\u00a0mot``),
    # so the source alone cannot predict it.
    text = re.sub(r"(?<![^\W_])Mr(?![^\W_])", "M", text)
    text = _SUFFIXES.sub(lambda m: m[1] or "I", text).translate(_LIGATURE_FORMS)
    if source:
        text = re.sub(r"([Nn])[°º]", r"\1o", text)
    return "".join(c for c in text if unicodedata.category(c).startswith("L") or unicodedata.category(c) == "Nd")


def _text_of(element: etree._Element, *, br_text: str = "") -> str:  # pyright: ignore[reportPrivateUsage]
    """Return the text content of an element, `sup` included; each `br` reads as `br_text`."""
    clone = copy.deepcopy(element)
    for br in clone.iter("{*}br") if br_text else ():
        br.text = br_text
    return etree.tostring(clone, method="text", encoding="unicode", with_tail=False)


# Feature: typogrify-command, Property 2: Letter invariant
@settings(max_examples=200, deadline=None)
@given(body=french_paragraph_bodies, quotes=st.booleans())
@example(body='"Mr."', quotes=True)
@example(body="Mr--mot", quotes=False)
def test_letter_invariant(body: str, quotes: bool) -> None:
    """Letters and digits keep their order and count, up to ligatures, ordinal suffixes, N° and Mr."""
    tree = parse_markup(PATH, document(body))
    normalize_tree(tree, PATH)
    paragraph = tree.getroot()[0][0]
    before = _text_of(paragraph, br_text="\n")
    typogrify_tree(tree.getroot(), path=PATH, quotes=quotes)
    assert _letters(_text_of(paragraph, br_text="\n"), source=False) == _letters(before, source=True)


_XML_WS = " \t\r\n"
_BEFORE = re.compile(rf"[{_XML_WS}]+(?=[;!?:»])")
_AFTER = re.compile(rf"(?<=«)[{_XML_WS}]+")


# Feature: typogrify-command, Property 3: No ordinary space around French punctuation
@settings(max_examples=200, deadline=None)
@given(body=french_paragraph_bodies, quotes=st.booleans())
def test_no_ordinary_space_around_french_punctuation(body: str, quotes: bool) -> None:
    """No XML whitespace before ``; ! ? : »`` or after ``«`` (``:`` between digits excepted)."""
    tree = parse_markup(PATH, document(body))
    normalize_tree(tree, PATH)
    typogrify_tree(tree.getroot(), path=PATH, quotes=quotes)
    text = _text_of(tree.getroot()[0][0], br_text="|").strip(_XML_WS)
    for match in _BEFORE.finditer(text):
        end = match.end()
        digits_around = text[end] == ":" and match.start() > 0 and text[match.start() - 1].isdigit()
        digits_around = digits_around and text[end + 1 : end + 2].isdigit()
        assert digits_around, f"ordinary space before {text[end]!r} in {text!r}"
    assert not _AFTER.search(text), f"ordinary space after « in {text!r}"


_PROTECTED_TAGS = ("code", "pre", "kbd", "samp", "var")
_URLS = ("http://a.example/x;y?z=1", "www.example.org/a!b", "https://ex.com/a'b\"c", "me@ex.org", "a.b@c.fr")
_TRIGGERS = st.lists(st.sampled_from(_ATOMS), min_size=1, max_size=6).map("".join)

_unchanged_piece = st.one_of(
    st.tuples(st.sampled_from(_PROTECTED_TAGS), _TRIGGERS).map(lambda tc: f"<{tc[0]}>{tc[1]}</{tc[0]}>"),
    st.sampled_from(_URLS).map(lambda url: f' <span class="u">{url}</span> '),
    _TRIGGERS.map(lambda s: f'<span lang="de">{s}</span>'),
)
_mixed_body = st.lists(st.one_of(_text, _unchanged_piece, st.just(" ")), min_size=1, max_size=8).map("".join)


def _frozen_texts(root: etree._Element) -> list[str]:  # pyright: ignore[reportPrivateUsage]
    """Return the text of every protected element, URL span and ``de`` passage, in document order."""
    nodes = cast(
        "list[etree._Element]",  # pyright: ignore[reportPrivateUsage]
        root.xpath(
            '//*[local-name()="code" or local-name()="pre" or local-name()="kbd" or local-name()="samp"'
            ' or local-name()="var" or @class="u" or @lang="de"]'
        ),
    )
    return [_text_of(node) for node in nodes]


# Feature: typogrify-command, Property 4: Protected, URL and foreign text unchanged
@settings(max_examples=200, deadline=None)
@given(body=_mixed_body, quotes=st.booleans())
def test_protected_url_and_foreign_text_unchanged(body: str, quotes: bool) -> None:
    """Protected elements, URL tokens and unregistered-language passages keep their text exactly."""
    tree = parse_markup(PATH, document(body))
    normalize_tree(tree, PATH)
    before = _frozen_texts(tree.getroot())
    typogrify_tree(tree.getroot(), path=PATH, quotes=quotes)
    assert _frozen_texts(tree.getroot()) == before


_NFD = ("e\u0301", "a\u0300", "o\u0302", "\u00e9", "c\u0327")
_extra_piece = st.one_of(
    st.just("<!--c  1 ; 2-->"),
    st.just("<?pi a ;b?>"),
    st.tuples(_text, st.sampled_from(_NFD)).map(
        lambda ta: f'<img src="a.png" alt="{(ta[0] + ta[1]).replace(chr(34), "&quot;")}" class="x"/>'
    ),
    _text.map(lambda s: f'<span id="i" title="{s.replace(chr(34), "&quot;")}">{s}</span>'),
    st.sampled_from(_NFD),
)
_structured_body = st.lists(
    st.one_of(_text, _extra_piece, _inline(_text)),
    min_size=1,
    max_size=8,
).map("".join)


def _unwrap_sups(root: etree._Element) -> None:  # pyright: ignore[reportPrivateUsage]
    """Replace every ``sup`` by its text and tail, merged into the neighbouring text."""
    for sup in reversed(list(root.iter("{*}sup"))):
        parent = sup.getparent()
        assert parent is not None
        assert not sup.attrib, "inserted sup must have no attribute"
        merged = (sup.text or "") + "".join(etree.tostring(c, encoding="unicode") for c in sup) + (sup.tail or "")
        previous = sup.getprevious()
        if previous is None:
            parent.text = (parent.text or "") + merged
        else:
            previous.tail = (previous.tail or "") + merged
        parent.remove(sup)


def _skeleton(root: etree._Element) -> list[object]:  # pyright: ignore[reportPrivateUsage]
    """Describe elements, nesting, attributes (img alt excepted), comments and PIs, without text."""
    out: list[object] = []
    for node in root.iter():
        if isinstance(node, (etree._Comment, etree._ProcessingInstruction)):  # pyright: ignore[reportPrivateUsage]
            out.append((str(node.tag), node.text, node.getparent() is None))
            continue
        attrs = {k: v for k, v in node.attrib.items() if not (etree.QName(node).localname == "img" and k == "alt")}
        out.append((node.tag, sorted(attrs.items()), len(node)))
    return out


def _texts(root: etree._Element) -> list[str]:  # pyright: ignore[reportPrivateUsage]
    """Return every text, tail and img alt value in document order."""
    out: list[str] = []
    for node in root.iter():
        if not isinstance(node, (etree._Comment, etree._ProcessingInstruction)):  # pyright: ignore[reportPrivateUsage]
            out.append(node.text or "")
        out.append(node.tail or "")
        if node.tag == "{http://www.w3.org/1999/xhtml}img":
            out.append(node.get("alt", ""))
    return out


# Feature: typogrify-command, Property 5: Structure invariant and NFC
@settings(max_examples=200, deadline=None)
@given(body=_structured_body, quotes=st.booleans())
def test_structure_invariant_and_nfc(body: str, quotes: bool) -> None:
    """Apart from inserted ``sup`` elements the tree keeps its shape; changed text is NFC."""
    tree = parse_markup(PATH, document(body))
    normalize_tree(tree, PATH)
    before = copy.deepcopy(tree.getroot())
    typogrify_tree(tree.getroot(), path=PATH, quotes=quotes)
    after = tree.getroot()
    _unwrap_sups(after)
    assert _skeleton(after) == _skeleton(before)
    for old, new in zip(_texts(before), _texts(after), strict=True):
        if new != old:
            assert unicodedata.is_normalized("NFC", new), repr(new)
