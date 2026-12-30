# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property tests for clet.lib.semanticator (shared strategy for Properties 1 to 6)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, cast

from hypothesis import example, given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.lib.markup import normalize_tree, parse_markup
from clet.lib.markup_writer import format_tree
from clet.lib.semanticator import semanticate_tree
from clet.lib.semantics.matching import SPACE_RUN
from clet.lib.typographer import PROTECTED
from clet.lib.xml_io import local_name

if TYPE_CHECKING:
    from clet.lib.xml_io import Element

PATH = Path("chapter.xhtml")

_ATOMS = [
    "mot", "Noël", "texte", "M.", "Mme", "Mlle", "Dr", "Dr.", "St-Jean", "St.", "XIX", "XIV", "IV", "V", "I", "MIX",
    "XIX<sup>e</sup>", "François I<sup>er</sup>", "t. II", "p. 5", "5 km", "5km", "3 ft.", "12 in.", "60 mph",
    "etc.", "N.B.", "P.S.", "A.D.", "av. J.-C.", "10 a.m.", "USA", "CIA", "http://a.b/c", "www.x.fr",
    ".", ",", ";", "!", "?", ":", "«", "»", "-", "…", " ", "  ", "\u00a0", "\u202f",
]  # fmt: skip

_text = st.lists(st.sampled_from(_ATOMS), max_size=8).map("".join)
_INLINE = (
    "i",
    "em",
    'span lang="en"',
    'span xml:lang="de"',
    'span xml:lang=""',
    "abbr",
    'span epub:type="z3998:roman"',
    "code",
)


def _wrap(spec: str, content: str) -> str:
    """Wrap ``content`` in the element opened by ``spec`` (tag plus attributes)."""
    return f"<{spec}>{content}</{spec.split()[0]}>"


_content = st.recursive(
    _text,
    lambda inner: st.lists(
        st.one_of(
            _text,
            st.tuples(st.sampled_from(_INLINE), inner).map(lambda sc: _wrap(*sc)),
            st.sampled_from(["<br/>", "<!--c XIV-->"]),
        ),
        max_size=4,
    ).map("".join),
    max_leaves=8,
)

_block = st.tuples(st.sampled_from(("p", "blockquote", "li")), _content).map(lambda tc: _wrap(*tc))
_blocks = st.lists(_block, min_size=1, max_size=3).map("".join)


def document(body: str, lang: str = "fr") -> str:
    """Wrap block markup in a minimal XHTML document declaring the ``epub`` prefix."""
    return (
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}">'
        f"<head><title>XIV</title></head><body>{body}</body></html>"
    )


semanticate_documents = st.builds(document, _blocks, st.sampled_from(("fr", "en")))
"""Whole XHTML documents shared by Properties 1, 4, 5 and 6."""


def semanticate(source: str) -> str:
    """Parse, normalize, semanticate and format ``source``."""
    tree = parse_markup(PATH, source)
    normalize_tree(tree, PATH)
    semanticate_tree(tree.getroot(), path=PATH)
    return format_tree(tree, path=PATH)


# Feature: semanticate-command, Property 1: Idempotence
@settings(max_examples=100, deadline=None)
@given(source=semanticate_documents)
@example(source=document("<p>Louis XIV et Mme Bovary, 5 km, XIX<sup>e</sup></p>"))
def test_idempotence(source: str) -> None:
    """Semanticating the Formatted_Output of the first pass yields identical bytes."""
    first = semanticate(source)
    assert semanticate(first) == first


_MEASURE = re.compile(rf"(?<!\d)(\d+)(?:{SPACE_RUN.pattern})?(mm|cm|km|mg|cg|kg|ml|cl)(?![\w'\u2019\-\u2011])")


# Feature: semanticate-command, Property 2: French text invariant
@settings(max_examples=100, deadline=None)
@given(content=_text)
@example(content="5 km 5km 5\u202fkm 5 kms 5 km-")
def test_french_text_invariant(content: str) -> None:
    """Only the Space_Run between digits and a metric unit changes (to one NBSP); tags are ignored."""
    tree = parse_markup(PATH, document(f"<p>{content}</p>"))
    normalize_tree(tree, PATH)
    paragraph = tree.getroot().find(".//{http://www.w3.org/1999/xhtml}p")
    assert paragraph is not None
    before = str(paragraph.xpath("string()"))
    semanticate_tree(tree.getroot(), path=PATH)
    expected = _MEASURE.sub("\\1\u00a0\\2", before)
    assert str(paragraph.xpath("string()")) == expected


# Atoms with none of the Req 10.3 rewrite tokens (imperial units, `in.`, mph, hp, initialisms, Ph.D., a.m./p.m.,
# TV, AD/BC, `s.`/`d.` after digits, compass sequences, 1D-4D, 4to-64mo).
_EN_ATOMS = [
    "word", "Noël", "text", "Mr.", "Mrs.", "Dr.", "St.", "St.\u00a0Paul", "Jr.", "etc.", "i.e.", "vs.", "Jan.", "p. 5",
    "XIX", "XIV", "IV", "xiv", "5 km", "5km", "5\u202fkm", "12 cm", "3 kms", "5 km-", "Chap. 3",
    ".", ",", ";", "!", "?", ":", "\u201c", "\u201d", "-", "\u2026", " ", "  ", "\u00a0", "\u202f",
]  # fmt: skip
_en_text = st.lists(st.sampled_from(_EN_ATOMS), max_size=8).map("".join)


# Feature: semanticate-command, Property 3: English text invariant
@settings(max_examples=100, deadline=None)
@given(content=_en_text)
@example(content="Mr. Smith, 5 km 5km 5\u202fkm 3 kms 5 km-")
def test_english_text_invariant(content: str) -> None:
    """Only the Space_Run between digits and a metric unit changes (to one NBSP); tags are ignored."""
    tree = parse_markup(PATH, document(f"<p>{content}</p>", "en"))
    normalize_tree(tree, PATH)
    paragraph = tree.getroot().find(".//{http://www.w3.org/1999/xhtml}p")
    assert paragraph is not None
    before = str(paragraph.xpath("string()"))
    semanticate_tree(tree.getroot(), path=PATH)
    expected = _MEASURE.sub("\\1\u00a0\\2", before)
    assert str(paragraph.xpath("string()")) == expected


_PLAIN = [atom for atom in _ATOMS if "<" not in atom and not atom.startswith(("http", "www"))]
_plain_text = st.lists(st.sampled_from(_PLAIN), max_size=8).map("".join)
_URLS = ["http://a.b/c", "www.x.fr/XIV", "http://e.fr/5km/Mme", "https://x.y/etc.", "a@b.fr", "http://z.org/Dr."]

# (element opening, closing tag) of the regions that must come out unchanged
_REGIONS = (
    ("code", "code"),
    ("pre", "pre"),
    ("abbr", "abbr"),
    ('span epub:type="z3998:roman"', "span"),
    ('span xml:lang="de"', "span"),
    ('span lang="de"', "span"),
    ('span xml:lang=""', "span"),
)


@st.composite
def _protected_blocks(draw: st.DrawFn) -> str:
    """Draw paragraphs mixing French candidates with protected, foreign and existing-semantic regions."""
    parts: list[str] = []
    for n in range(draw(st.integers(1, 6))):
        if draw(st.booleans()):
            parts.append(f" {draw(st.sampled_from(_URLS))} ")
        else:
            opening, closing = draw(st.sampled_from(_REGIONS))
            parts.append(f'<{opening} id="r{n}">{draw(_plain_text)}</{closing}>')
        parts.append(draw(_plain_text))
    return f"<p>{''.join(parts)}</p>"


def _region_state(root: Element) -> list[tuple[str, int]]:
    """Return the text and the descendant element count of every region with an id."""
    regions = cast("list[Element]", root.xpath("//*[@id]"))
    return [(str(r.xpath("string()")), len(list(r.iter()))) for r in regions]


# Feature: semanticate-command, Property 4: Protected, URL and foreign text unchanged
@settings(max_examples=100, deadline=None)
@given(body=_protected_blocks())
@example(body='<p>Mme <code id="r0">Mme XIV 5km</code> <span xml:lang="de" id="r1">Dr. XIV</span> www.x.fr/XIV</p>')
def test_protected_url_and_foreign_text_unchanged(body: str) -> None:
    """Regions that no Rule_Set may touch keep their text and gain no element."""
    tree = parse_markup(PATH, document(body))
    normalize_tree(tree, PATH)
    root = tree.getroot()
    before = _region_state(root)
    urls = [u for u in _URLS if u in body]
    semanticate_tree(root, path=PATH)
    assert _region_state(root) == before
    nodes = [str(t) for t in cast("list[object]", root.xpath("//text()"))]
    assert all(any(u in node for node in nodes) for u in urls)


_MARK = "orig"
_EPUB_TYPE = "{http://www.idpf.org/2007/ops}type"


def _skeleton(element: Element) -> object:
    """Return tag, comparable attributes, comment/PI text and children of an element, ignoring text and tails."""
    if callable(element.tag):
        return (repr(element.tag), element.text)
    attributes = {k: v for k, v in element.attrib.items() if k not in {_EPUB_TYPE, "class", _MARK}}
    return (element.tag, attributes, [_skeleton(child) for child in element])


def _unwrap(element: Element) -> None:
    """Remove a text-only element, merging its text and tail into the previous sibling or the parent."""
    parent = element.getparent()
    assert parent is not None
    merged = (element.text or "") + (element.tail or "")
    previous = element.getprevious()
    if previous is None:
        parent.text = (parent.text or "") + merged
    else:
        previous.tail = (previous.tail or "") + merged
    parent.remove(element)


# Feature: semanticate-command, Property 5: Structure and nesting invariant
@settings(max_examples=100, deadline=None)
@given(source=semanticate_documents)
@example(source=document('<p>Mme <abbr>Dr</abbr> <span epub:type="z3998:roman">XIV</span> <i>Louis XIV</i> 5 km</p>'))
def test_structure_and_nesting_invariant(source: str) -> None:
    """Inserted elements hold only text and sit in unprotected body markup; removing them restores the tree."""
    tree = parse_markup(PATH, source)
    normalize_tree(tree, PATH)
    root = tree.getroot()
    for element in root.iter(etree.Element):
        element.set(_MARK, "")
    before = _skeleton(root)
    semanticate_tree(root, path=PATH)
    inserted = [e for e in root.iter(etree.Element) if e.get(_MARK) is None]
    for element in inserted:
        assert local_name(element) in {"abbr", "span"}
        assert len(element) == 0
        ancestors = list(element.iterancestors())
        assert all(a.get(_MARK) is not None for a in ancestors)
        assert all(
            local_name(a) not in PROTECTED | {"abbr", "head"} and a.get(_EPUB_TYPE) != "z3998:roman" for a in ancestors
        )
    for element in inserted:
        _unwrap(element)
    assert _skeleton(root) == before


_OPS = "http://www.idpf.org/2007/ops"


def _undeclared(body: str, lang: str) -> str:
    """Return a document whose root does not declare the ``epub`` prefix."""
    return document(body, lang).replace(f' xmlns:epub="{_OPS}"', "")


_undeclared_documents = st.builds(
    _undeclared, _blocks.filter(lambda b: "epub:type" not in b), st.sampled_from(("fr", "en"))
)


# Feature: semanticate-command, Property 6: Well-formed output with one OPS epub binding
@settings(max_examples=100, deadline=None)
@given(source=st.one_of(semanticate_documents, _undeclared_documents))
@example(source=document("<p>Mme Bovary</p>").replace(f' xmlns:epub="{_OPS}"', ""))
def test_well_formed_output_with_one_ops_binding(source: str) -> None:
    """Output re-parses, declares epub once on the root (OPS namespace) and every epub:type resolves to it."""
    output = semanticate(source)
    root = parse_markup(PATH, output).getroot()
    types = [a for e in root.iter(etree.Element) for a in e.attrib if a == _EPUB_TYPE]
    if not types:
        return  # property applies only to documents that receive at least one epub:type
    assert output.count("xmlns:epub=") == 1
    assert root.nsmap.get("epub") == _OPS
    assert output.count("epub:type=") == len(types)
