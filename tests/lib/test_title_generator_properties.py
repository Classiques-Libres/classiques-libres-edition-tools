# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property tests for clet.lib.title_generator."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.errors import BuildError
from clet.lib.markup import normalize_tree, parse_markup
from clet.lib.markup_writer import format_tree
from clet.lib.title_generator import generate_title, set_title, title_elements

if TYPE_CHECKING:
    from clet.lib.xml_io import Element

_PATH = Path("chapter-1.xhtml")
_NBSP = "\u00a0"
# Expected strings of the shipped tables, written out so the model does not call the code under test.
_TITLEPAGE = {"fr": "Page de titre", "en": "Titlepage"}
_FRONTISPIECE = {"fr": "Frontispice", "en": "Frontispiece"}
_TYPES = {
    "fr": {"preface": "Préface", "dedication": "Dédicace"},
    "en": {"preface": "Preface", "dedication": "Dedication"},
}

_text = st.text(alphabet="abcé  ", min_size=1, max_size=8).filter(lambda s: s.strip() != "")
_languages = st.sampled_from(["fr", "en"])
_tokens = st.lists(st.sampled_from(["chapter", "part", "volume", "division", "halftitlepage"]), unique=True, max_size=3)
_lone_tokens = st.lists(
    st.sampled_from(["chapter", "z3998:novel", "z3998:frontispiece", "preface", "dedication", "foo-bar"]),
    unique=True,
    max_size=3,
)


class _Child(NamedTuple):
    """A child of a generated ``hgroup``."""

    kind: str
    text: str
    note: bool


_children = st.lists(
    st.builds(_Child, st.sampled_from(["title", "subtitle", ""]), _text, st.booleans()), min_size=1, max_size=3
)


class _Case(NamedTuple):
    """A generated document with its expected title (``None`` when a BuildError is expected)."""

    xml: str
    language: str
    expected: str | None


def _attr(tokens: list[str]) -> str:
    """Render an ``epub:type`` attribute, or nothing for no token."""
    return f' epub:type="{" ".join(tokens)}"' if tokens else ""


def _document(language: str, body: str) -> str:
    """Wrap a body in an XHTML document with the given language."""
    return (
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
        f' xml:lang="{language}"><head><title>x</title></head><body>{body}</body></html>'
    )


def _norm(title: str) -> str:
    """Collapse runs of XML whitespace and trim (the generated text has no other special space)."""
    return re.sub(r"[ \t\n\r]+", " ", title).strip(" ")


def _child_xml(child: _Child) -> str:
    """Render a hgroup child, with a ``noteref`` link that must not reach the title."""
    note = '<a epub:type="noteref" href="#n1">9</a>' if child.note else ""
    return f"<p{_attr([child.kind] if child.kind else [])}>{child.text}{note}</p>"


def _hgroup_title(tokens: list[str], children: list[_Child], language: str) -> str:
    """Model of Requirements 4.3 to 4.7: the title of a Title_Hgroup."""
    if not {"part", "division", "volume"} & set(tokens) and ("halftitlepage" in tokens or children[0].kind == "title"):
        children = [c for c in children if c.kind != "subtitle"]
    return _norm((_NBSP + ": " if language == "fr" else ": ").join(c.text for c in children[:2]))


def _lone_title(tokens: list[str], language: str) -> str:
    """Model of Requirements 4.10 and 4.11 for the types of the lone section."""
    for token in tokens:
        if token == "z3998:frontispiece":
            return _FRONTISPIECE[language]
        if ":" not in token:
            if token in _TYPES[language]:
                return _TYPES[language][token]
            words = token.replace("-", " ")
            if language == "en":
                return " ".join(w.capitalize() for w in words.split(" "))
            return words[:1].upper() + words[1:]
    return ""


@st.composite
def _cases(draw: st.DrawFn) -> _Case:
    """Draw a document of one of the shapes of Requirement 4."""
    language = draw(_languages)
    shape = draw(st.sampled_from(["titlepage", "hgroup", "nested", "no-section", "empty", "heading", "lone", "none"]))
    tokens = draw(_tokens)
    if shape == "titlepage":
        body = f'<section epub:type="titlepage">{_child_xml(_Child("title", "ignored", False))}</section>'
        return _Case(_document(language, body), language, _TITLEPAGE[language])
    if shape in {"hgroup", "nested"}:
        children = draw(_children)
        group = f"<hgroup>{''.join(_child_xml(c) for c in children)}</hgroup>"
        if shape == "nested":
            inner = draw(_tokens)
            body = f"<section{_attr(tokens)}><section{_attr(inner)}>{group}</section></section>"
            tokens = inner
        else:
            body = f"<section{_attr(tokens)}>{group}</section>"
        return _Case(_document(language, body), language, _hgroup_title(tokens, children, language))
    if shape == "no-section":
        group = f"<hgroup>{_child_xml(_Child('title', 'a', False))}</hgroup>"
        return _Case(_document(language, f"<nav>{group}</nav>"), language, None)
    if shape == "empty":
        return _Case(_document(language, f"<section{_attr(tokens)}><hgroup/></section>"), language, None)
    if shape == "heading":
        first, second = draw(_text), draw(_text)
        note = '<a epub:type="noteref" href="#n1">9</a>'
        body = f"<section{_attr(tokens)}><h2>{first}{note}</h2><h3>{second}</h3></section>"
        return _Case(_document(language, body), language, _norm(first))
    if shape == "lone":
        lone = draw(_lone_tokens)
        return _Case(
            _document(language, f"<section{_attr(lone)}><p>text</p></section>"), language, _lone_title(lone, language)
        )
    # Two sibling sections without heading: no lone section, so no title.
    body = f"<section{_attr(tokens)}><p>a</p></section><section{_attr(tokens)}><p>b</p></section>"
    return _Case(_document(language, body), language, "")


# Feature: build-commands, Property 2: Title deduction
# **Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 4.12**
@settings(max_examples=100)
@given(case=_cases())
def test_generate_title_matches_model(case: _Case) -> None:
    """The title equals the independent model; invalid hgroups raise a BuildError naming the file."""
    root = etree.fromstring(case.xml.encode("utf-8"))
    if case.expected is None:
        with pytest.raises(BuildError, match=re.escape(str(_PATH))):
            generate_title(root, path=_PATH)
    else:
        assert generate_title(root, path=_PATH) == case.expected


_NNBSP = "\u202f"
_WORD_JOINER = "\u2060"
_raw_titles = st.text(alphabet=["a", "é", " ", "\t", "\n", "\r", _NBSP, _NNBSP, _WORD_JOINER], max_size=20)


def _heading_title(language: str, text: str) -> str:
    """Generate the title of a document whose only heading holds ``text``."""
    xml = _document(language, f"<section><h1>{text}</h1></section>")
    return generate_title(etree.fromstring(xml.encode("utf-8")), path=_PATH)


# Feature: build-commands, Property 3: Title normalization
# **Validates: Requirements 4.13, 15.4**
@settings(max_examples=100)
@given(text=_raw_titles, language=_languages)
def test_generated_title_is_normalized(text: str, language: str) -> None:
    """The title has no whitespace run, word joiner or edge whitespace, keeps NBSP only for French, and is stable."""
    title = _heading_title(language, text)
    assert not re.search(r"[ \t\n\r]{2}", title)
    assert _WORD_JOINER not in title
    assert title == title.strip(" \t\n\r")
    if language != "fr":
        assert _NBSP not in title
    else:
        assert title.count(_NBSP) == text.count(_NBSP)
        assert title.count(_NNBSP) == text.count(_NNBSP)
    assert _heading_title(language, title) == title


def _outside_titles(root: Element) -> list[tuple[object, ...]]:
    """Describe every element that is neither a Title_Element nor inside one (own data only, not children)."""
    titles = title_elements(root)
    return [
        (e.tag, dict(e.attrib), e.text, e.tail)
        for e in root.iter()
        if e not in titles and e.getparent() not in titles and not any(c in titles for c in e)
    ]


def _write(text: str) -> tuple[str, str]:
    """Parse, title and format a document; return the title and the output.

    Asserts on the way that the Title_Elements hold only the title and that the other nodes are unchanged.
    """
    tree = parse_markup(_PATH, text)
    normalize_tree(tree, _PATH)
    root = tree.getroot()
    title = generate_title(root, path=_PATH)
    others = _outside_titles(root)
    set_title(root, title)
    assert _outside_titles(root) == others
    for element in title_elements(root):
        assert element.text == title
        assert len(element) == 0
    return title, format_tree(tree, path=_PATH)


_heads = st.lists(
    st.sampled_from(["<title>old</title>", "<title>a<b>b</b>c</title>", "<title/>"]), min_size=1, max_size=3
)


# Feature: build-commands, Property 4: Title writing and idempotence
# **Validates: Requirements 5.1, 5.4, 5.5, 3.8**
@settings(max_examples=100)
@given(titles=_heads, text=_text, language=_languages)
def test_set_title_writes_and_is_idempotent(titles: list[str], text: str, language: str) -> None:
    """Every Title_Element gets the title, other nodes are kept, and a second run changes no byte."""
    body = f'<section><h1>{text}</h1><p epub:type="x">keep</p></section>'
    head = f"<head><meta charset='utf-8'/>{''.join(titles)}</head>"
    document = _document(language, body).replace("<head><title>x</title></head>", head)
    title, first = _write(document)
    assert title != ""
    assert first.count(f"<title>{title}</title>") == len(titles)
    title_again, second = _write(first)
    assert title_again == title
    assert second == first
