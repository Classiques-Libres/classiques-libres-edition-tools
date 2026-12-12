# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.templates (properties 8, 12, 13, 14, 27, 28, 29 of the create-draft design)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.errors import CletError
from clet.lib.licenses import LICENSES, License
from clet.lib.strings import load_strings
from clet.lib.templates import (
    fill_colophon,
    fill_content_opf,
    fill_template,
    fill_uncopyright,
)
from clet.lib.typography.registry import apply_typography
from clet.lib.xml_io import XHTML_NS, Element, parse_xml, write_xml

DC = "{http://purl.org/dc/elements/1.1/}"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
SOURCE = "https://fr.wikisource.org/wiki/Test"
SETTINGS = settings(max_examples=100, deadline=None)

_chars = st.characters(exclude_categories=("Cs", "Cc"), exclude_characters="\ufffe\uffff")
# Always-present letter keeps slugs non-empty; the special characters are sampled often.
names: st.SearchStrategy[str] = st.tuples(
    st.sampled_from("ABab"), st.text(st.one_of(st.sampled_from('&<>"{}'), _chars), max_size=20)
).map(lambda parts: parts[0] + parts[1])
optional_names: st.SearchStrategy[str | None] = st.none() | names
tags = st.from_regex(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8}){0,2}", fullmatch=True)
license_ids = st.sampled_from(sorted(LICENSES))


def _by_id(root: Element, ident: str) -> Element | None:
    """Return the element with the given id, or None."""
    return next((e for e in root.iter("*") if e.get("id") == ident), None)


def build_all(
    *,
    language: str = "fr",
    title: str = "Titre",
    author: str = "Auteur",
    translator: str | None = None,
    illustrator: str | None = None,
    source: str | None = SOURCE,
    email: str | None = "a@b.org",
    license_: License = LICENSES["cc-by-4.0"],
) -> dict[str, Element]:
    """Fill every filled template; returns name to tree."""
    strings = load_strings(language)
    return {
        "content.opf": fill_content_opf(
            authors=[author],
            title=title,
            license_=license_,
            source_url=source,
            strings=strings,
            language_tag=language,
            translator=translator,
            illustrator=illustrator,
        ),
        "colophon.xhtml": fill_colophon(
            title=title,
            authors=[author],
            email=email,
            translator=translator,
            illustrator=illustrator,
            source_url=source,
            strings=strings,
            language_tag=language,
        ),
        "titlepage.xhtml": fill_template(
            "titlepage.xhtml",
            {"TITLE": title, "AUTHOR": author, "TRANSLATOR": translator, "ILLUSTRATOR": illustrator},
            strings,
            language,
        ),
        "uncopyright.xhtml": fill_uncopyright(
            license_=license_, source_url=source, strings=strings, language_tag=language
        ),
    }


def _tree(root: Element) -> list[tuple[str, dict[str, str], str | None, str | None]]:
    """Flatten a tree to comparable tuples."""
    return [(str(e.tag), {str(k): str(v) for k, v in e.attrib.items()}, e.text, e.tail) for e in root.iter("*")]


def _text(root: Element) -> str:
    """Return all text and attribute values of a tree."""
    return "".join(
        [*(e.text or "" for e in root.iter("*")), *(str(v) for e in root.iter("*") for v in e.attrib.values())]
    )


# Feature: create-draft-command, Property 8: Optional metadata appears iff provided
@SETTINGS
@given(translator=optional_names, illustrator=optional_names)
def test_optional_metadata_iff_provided(translator: str | None, illustrator: str | None) -> None:
    """Translator and illustrator appear in every file iff given (Requirement 3.3)."""
    docs = build_all(translator=translator, illustrator=illustrator)
    for name, root in docs.items():
        for ident, value in (("translator", translator), ("illustrator", illustrator)):
            present = _by_id(root, ident) is not None
            if name == "uncopyright.xhtml":
                assert not present
            else:
                assert present == (value is not None), (name, ident)
        if translator is not None and name != "uncopyright.xhtml":
            assert translator in _text(root)
        if illustrator is not None and name != "uncopyright.xhtml":
            assert illustrator in _text(root)


def test_opf_refinements_removed_with_contributor() -> None:
    """The role meta refining an absent translator goes too."""
    opf = build_all()["content.opf"]
    assert _by_id(opf, "translator-role") is None
    assert "#translator" not in etree.tostring(opf, encoding="unicode")


# Feature: create-draft-command, Property 12: XML escaping is single-pass
@SETTINGS
@given(title=names, author=names, translator=names)
def test_escaping_single_pass(title: str, author: str, translator: str) -> None:
    """Values with ``& < > "`` serialize and parse back identical (Requirement 3.5)."""
    docs = build_all(title=title, author=author, translator=translator)
    for root in docs.values():
        reparsed = parse_xml(etree.tostring(root, encoding="utf-8"))
        assert _tree(reparsed) == _tree(root)
    colophon = parse_xml(etree.tostring(docs["colophon.xhtml"], encoding="utf-8"))
    assert getattr(_by_id(colophon, "title"), "text", None) == title
    assert getattr(_by_id(colophon, "author"), "text", None) == author
    assert getattr(_by_id(colophon, "translator-name"), "text", None) == translator
    opf = parse_xml(etree.tostring(docs["content.opf"], encoding="utf-8"))
    assert opf.find(f".//{DC}title").text == title  # pyright: ignore[reportOptionalMemberAccess]


def test_placeholder_like_value_is_literal() -> None:
    """``{{`` in a value is kept as is and never rescanned or rejected."""
    docs = build_all(title="{{AUTHOR}} {{T:x}} {{", author="a{{")
    colophon = docs["colophon.xhtml"]
    assert getattr(_by_id(colophon, "title"), "text", None) == "{{AUTHOR}} {{T:x}} {{"


def test_missing_string_raises() -> None:
    """A ``{{T:key}}`` without a string is an internal error, reported."""
    with pytest.raises(CletError):
        fill_template("colophon.xhtml", {"TITLE": "t", "AUTHOR": "a"}, {}, "en")


# Feature: create-draft-command, Property 13: Round trip
@SETTINGS
@given(title=names, author=names, translator=optional_names, source=st.sampled_from([SOURCE, None]))
def test_round_trip(title: str, author: str, translator: str | None, source: str | None) -> None:
    """Serialize, parse and re-serialize gives the same bytes and tree (Requirements 3.6, 8.4)."""
    for root in build_all(title=title, author=author, translator=translator, source=source).values():
        first = etree.tostring(root, xml_declaration=True, encoding="utf-8")
        second = etree.tostring(parse_xml(first), xml_declaration=True, encoding="utf-8")
        assert first == second


# Feature: create-draft-command, Property 14: Bytes (no BOM, no CR)
@SETTINGS
@given(title=names, author=names)
def test_written_bytes(title: str, author: str) -> None:
    """Files written by write_xml have no BOM and no CR (Requirement 3.7)."""
    with tempfile.TemporaryDirectory() as folder:
        for name, root in build_all(title=title, author=author).items():
            path = Path(folder) / name
            write_xml(path, root)
            data = path.read_bytes()
            assert not data.startswith(b"\xef\xbb\xbf")
            assert b"\r" not in data
            assert _tree(parse_xml(data)) == _tree(root)


# Feature: create-draft-command, Property 27: Template text follows the book language
@SETTINGS
@given(language=st.sampled_from(["fr", "fr-CA", "en", "en-GB", "de", "zz-Latn"]) | tags, title=names)
def test_text_follows_language(language: str, title: str) -> None:
    """No ``{{`` is left; text comes from the language strings with English fallback (9.2-9.5)."""
    docs = build_all(language=language, title=title)
    strings = load_strings(language)
    for key, ident in (("colophon-heading", "h2"), ("colophon-title", "title")):
        found = docs["colophon.xhtml"].find(f".//{{{XHTML_NS}}}{ident}")
        assert found is not None
        assert found.text == apply_typography(language, strings[key])
    colophon = docs["colophon.xhtml"]
    email = _by_id(colophon, "email")
    assert email is not None
    assert email.text == apply_typography(language, strings["colophon-email-before"])


@pytest.mark.parametrize(("language", "expected"), [("fr", "Colophon"), ("en", "Colophon"), ("de", "Colophon")])
def test_no_placeholder_left_with_plain_values(language: str, expected: str) -> None:
    """With ordinary values no ``{{`` survives in any file."""
    for root in build_all(language=language, translator="T", illustrator="I").values():
        assert "{{" not in etree.tostring(root, encoding="unicode")
    heading = build_all(language=language)["colophon.xhtml"].find(f".//{{{XHTML_NS}}}h2")
    assert heading is not None
    assert heading.text == expected


def test_french_and_unsupported_languages() -> None:
    """French text differs from English, and an unsupported language gets English."""

    def contact(language: str) -> str:
        email = _by_id(build_all(language=language)["colophon.xhtml"], "email")
        assert email is not None
        return email.text or ""

    assert contact("fr") == "Contact\u00a0: "
    assert contact("xx") == contact("en") != contact("fr")


# Feature: create-draft-command, Property 28: Language written everywhere
@SETTINGS
@given(language=tags)
def test_language_written_everywhere(language: str) -> None:
    """The tag appears as given in dc:language and in xml:lang and lang of every XHTML root (2.4)."""
    docs = build_all(language=language)
    opf = docs.pop("content.opf")
    assert opf.get(XML_LANG) == language
    assert [e.text for e in opf.iter(f"{DC}language")] == [language]
    for root in docs.values():
        assert root.tag == f"{{{XHTML_NS}}}html"
        assert root.get(XML_LANG) == language
        assert root.get("lang") == language


# Feature: create-draft-command, Property 29: License is reflected everywhere
@SETTINGS
@given(license_id=license_ids, source=st.sampled_from([SOURCE, None]))
def test_license_reflected(license_id: str, source: str | None) -> None:
    """dc:rights and the uncopyright page carry the license URL; the source appears iff attribution (10.5-10.7)."""
    lic = LICENSES[license_id]
    docs = build_all(license_=lic, source=source)
    opf = docs["content.opf"]
    assert opf.find(f".//{DC}rights").text == lic.url  # pyright: ignore[reportOptionalMemberAccess]
    page = docs["uncopyright.xhtml"]
    assert _by_id(page, "license-url").get("href") == lic.url  # pyright: ignore[reportOptionalMemberAccess]
    assert (_by_id(page, "source-credit") is not None) == (lic.attribution and source is not None)
    assert (source is not None and lic.attribution) == (source is not None and source in _text(page))
    strings = load_strings("fr")
    link = _by_id(page, "license-url")
    assert link is not None
    assert link.text == apply_typography("fr", strings[f"license-{lic.id}-name"])
