# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Example tests for clet.lib.toc_generator."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from helpers import make, make_project
from lxml import etree

from clet.errors import BuildError
from clet.lib.opf_project import load_project
from clet.lib.toc_generator import rebuild_toc

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from clet.lib.opf_project import Project

_XHTML = "{http://www.w3.org/1999/xhtml}"
_NAMESPACES = re.compile(r' xmlns(?::\w+)?="[^"]*"')
_NB = "\u00a0"
_FRONT = ' epub:type="frontmatter"'
_BACK = ' epub:type="backmatter"'


def _doc(body: str, attrs: str = "", title: str | None = "T") -> str:
    """Write an XHTML document with the XHTML and EPUB namespaces."""
    head = f"<head><title>{title}</title></head>" if title is not None else "<head/>"
    return (
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
        f"{head}<body{attrs}>{body}</body></html>"
    )


_TOC = _doc(
    '<nav epub:type="toc"><ol><li><a href="x">x</a></li></ol></nav><nav epub:type="landmarks"><ol/></nav>',
    title="Toc",
)


def _book(
    root: Path,
    files: Mapping[str, str | bytes],
    *,
    language: str = "fr",
    toc: str | bytes | None = _TOC,
    spine: str | None = None,
    ghosts: tuple[str, ...] = (),
    nav: bool = True,
    language_xml: str | None = None,
) -> Project:
    """Write a project whose spine lists ``files`` then ``ghosts`` (ids ``i0``, ``i1``...), and load it.

    ``toc=None`` writes no Toc_File; ``spine`` replaces the whole ``spine`` element; ``ghosts`` are listed but not
    written.
    """
    contents = dict(files)
    if toc is not None:
        contents["toc.xhtml"] = toc
    make_project(root, contents)
    names = [*files, *ghosts]
    items = "".join(
        f'<item id="i{n}" href="{name}" media-type="application/xhtml+xml"/>' for n, name in enumerate(names)
    )
    nav_item = '<item id="toc" href="toc.xhtml" media-type="application/xhtml+xml"{}/>'.format(
        ' properties="nav"' if nav else ""
    )
    refs = "".join(f'<itemref idref="i{n}"/>' for n in range(len(names)))
    make(
        root / "src" / "epub",
        "content.opf",
        '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"{language_xml if language_xml is not None else f'<dc:language>{language}</dc:language>'}"
        f"<dc:title>Titre</dc:title></metadata><manifest>{nav_item}{items}</manifest>"
        f"{spine if spine is not None else f'<spine>{refs}</spine>'}</package>\n",
    )
    return load_project(root)


def _lists(project: Project) -> list[str]:
    """Return the compact serialization of the ``ol`` of each of the two ``nav`` of the generated Toc_File."""
    output = rebuild_toc(project).output
    assert output is not None
    navs = etree.fromstring(output.data).findall(f".//{_XHTML}nav")
    assert len(navs) == 2
    lists: list[str] = []
    for nav in navs:
        ol = nav.find(f"{_XHTML}ol")
        assert ol is not None
        text = _NAMESPACES.sub("", etree.tostring(ol, encoding="unicode", with_tail=False))
        lists.append(re.sub(r">\s+<", "><", text))
    return lists


def _toc(project: Project) -> str:
    """Return the compact table of contents list."""
    return _lists(project)[0]


def _chapter(inner: str, attrs: str = "") -> str:
    """Wrap headings in a section."""
    return f"<section{attrs}>{inner}</section>"


def _a(text: str, href: str = "a.xhtml", attrs: str = "") -> str:
    """Return a one-entry ``ol``, as it serializes."""
    return f'<ol><li><a href="{href}"{attrs}>{text}</a></li></ol>'


# Requirement 10: sources


def test_spine_order_is_kept_and_toc_file_is_excluded(tmp_path: Path) -> None:
    """Req 10.1: entries follow the spine, and the Toc_File listed in the spine gives none."""
    files = {"a.xhtml": _doc(_chapter("<h2>A</h2>")), "b.xhtml": _doc(_chapter("<h2>B</h2>"))}
    spine = '<spine><itemref idref="i1"/><itemref idref="toc"/><itemref idref="i0"/></spine>'
    project = _book(tmp_path, files, spine=spine)
    assert _toc(project) == '<ol><li><a href="b.xhtml">B</a></li><li><a href="a.xhtml">A</a></li></ol>'


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"spine": ""}, "no spine"),
        ({"spine": '<spine><itemref idref="nope"/></spine>'}, "nope"),
        ({"ghosts": ("gone.xhtml",)}, "gone.xhtml"),
        ({"nav": False}, "nav"),
    ],
    ids=["no-spine", "unknown-idref", "missing-file", "no-nav-item"],
)
def test_unusable_package_is_refused(tmp_path: Path, options: dict[str, object], message: str) -> None:
    """Req 10.1: a missing spine, item, file or nav item is a BuildError naming the problem."""
    project = _book(tmp_path, {"a.xhtml": _doc(_chapter("<h2>A</h2>"))}, **options)  # pyright: ignore[reportArgumentType]
    with pytest.raises(BuildError, match=message):
        rebuild_toc(project)


@pytest.mark.parametrize(
    "toc",
    [None, "<html", _doc('<nav epub:type="toc"><ol/></nav>')],
    ids=["missing", "malformed", "one-nav"],
)
def test_unusable_toc_file_is_refused(tmp_path: Path, toc: str | None) -> None:
    """Req 10.2: a missing, malformed or one-nav Toc_File is a BuildError naming it."""
    project = _book(tmp_path, {"a.xhtml": _doc(_chapter("<h2>A</h2>"))}, toc=toc)
    with pytest.raises(BuildError, match=r"toc\.xhtml"):
        rebuild_toc(project)


@pytest.mark.parametrize("language_xml", ["", "<dc:language> </dc:language>"], ids=["absent", "blank"])
def test_missing_language_is_refused(tmp_path: Path, language_xml: str) -> None:
    """Req 10.3: no non-empty ``dc:language`` is a BuildError."""
    project = _book(tmp_path, {"a.xhtml": _doc(_chapter("<h2>A</h2>"))}, language_xml=language_xml)
    with pytest.raises(BuildError, match=r"dc:language"):
        rebuild_toc(project)


def test_headingless_file_uses_its_title_element(tmp_path: Path) -> None:
    """Req 10.5: a file without heading gives one item titled by its title element, nested by ``data-parent``."""
    files = {
        "a.xhtml": _doc(_chapter("<h2>A</h2>", ' id="p1"')),
        "b.xhtml": _doc(_chapter('<p data-parent="p1">x</p>'), title="B"),
        "c.xhtml": _doc(_chapter("<p>x</p>"), title="C"),
    }
    assert _toc(_book(tmp_path, files)) == (
        '<ol><li><a href="a.xhtml">A</a><ol><li><a href="b.xhtml">B</a></li></ol></li>'
        '<li><a href="c.xhtml">C</a></li></ol>'
    )


def test_headingless_file_without_content_is_refused(tmp_path: Path) -> None:
    """Req 10.6: no heading and none of ``p``, ``header``, ``img`` is a BuildError naming the file."""
    project = _book(tmp_path, {"empty.xhtml": _doc("<section><div>x</div></section>")})
    with pytest.raises(BuildError, match=r"empty\.xhtml"):
        rebuild_toc(project)


@pytest.mark.parametrize("title", [None, " "], ids=["missing", "blank"])
def test_headingless_file_without_title_is_refused(tmp_path: Path, title: str | None) -> None:
    """Req 10.7: no heading and a missing or empty title element is a BuildError naming the file."""
    project = _book(tmp_path, {"notitle.xhtml": _doc(_chapter("<p>x</p>"), title=title)})
    with pytest.raises(BuildError, match=r"notitle\.xhtml"):
        rebuild_toc(project)


def test_file_without_body_is_refused(tmp_path: Path) -> None:
    """Req 10.9: a file without ``body`` is a BuildError naming it."""
    nobody = '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>T</title></head></html>'
    with pytest.raises(BuildError, match=r"nobody\.xhtml"):
        rebuild_toc(_book(tmp_path, {"nobody.xhtml": nobody}))


@pytest.mark.parametrize("content", [b"<html>\xff</html>", "<html><body>"], ids=["invalid-utf8", "malformed"])
def test_unreadable_file_is_refused(tmp_path: Path, content: str | bytes) -> None:
    """Req 10.10: invalid UTF-8 or malformed XML is a BuildError naming the file."""
    with pytest.raises(BuildError, match=r"bad\.xhtml"):
        rebuild_toc(_book(tmp_path, {"bad.xhtml": content}))


# Requirement 11: titles


_SUB = '<p epub:type="subtitle">Sous</p>'


@pytest.mark.parametrize(
    ("language", "attrs", "inner", "expected"),
    [
        ("fr", "", '<h2 epub:type="z3998:roman">IV</h2>', _a("IV", "ch.xhtml", ' epub:type="z3998:roman"')),
        (
            "fr",
            "",
            f'<hgroup><h2 epub:type="z3998:roman">IV</h2>{_SUB}</hgroup>',
            _a(f'<span epub:type="z3998:roman">IV</span>{_NB}: Sous', "ch.xhtml"),
        ),
        (
            "en",
            "",
            f'<hgroup><h2 epub:type="z3998:roman">IV</h2>{_SUB}</hgroup>',
            _a('<span epub:type="z3998:roman">IV</span>: Sous', "ch.xhtml"),
        ),
        (
            "fr",
            "",
            '<hgroup><h2 epub:type="z3998:roman">IV</h2><p epub:type="subtitle" xml:lang="la">Mare</p></hgroup>',
            _a(f'<span epub:type="z3998:roman">IV</span>{_NB}: <span xml:lang="la">Mare</span>', "ch.xhtml"),
        ),
        ("fr", "", '<h2 epub:type="z3998:ordinal">Premier</h2>', _a("Premier", "ch.xhtml")),
        (
            "fr",
            "",
            f'<hgroup><h2 epub:type="z3998:ordinal">Premier</h2>{_SUB}</hgroup>',
            _a(f"Premier{_NB}: Sous", "ch.xhtml"),
        ),
        (
            "en",
            "",
            f'<hgroup><h2 epub:type="z3998:ordinal">First</h2>{_SUB}</hgroup>',
            _a("First: Sous", "ch.xhtml"),
        ),
        (
            "fr",
            "",
            (
                '<hgroup><p><span epub:type="se:label">Chapitre</span> '
                '<span epub:type="z3998:ordinal">premier</span></p>'
                f"{_SUB}</hgroup>"
            ),
            _a(f"Chapitre premier{_NB}: Sous", "ch.xhtml"),
        ),
        ("fr", "", f"<hgroup><h2>Titre</h2>{_SUB}</hgroup>", _a("Titre", "ch.xhtml")),
        ("fr", "", '<h2 epub:type="title">Titre</h2>', _a("Titre", "ch.xhtml")),
        ("fr", ' epub:type="part"', f"<hgroup><h2>Titre</h2>{_SUB}</hgroup>", _a(f"Titre{_NB}: Sous", "ch.xhtml")),
        ("en", ' epub:type="volume"', f"<hgroup><h2>Title</h2>{_SUB}</hgroup>", _a("Title: Sous", "ch.xhtml")),
        ("fr", ' epub:type="part"', f"<hgroup><h2>Quoi ?</h2>{_SUB}</hgroup>", _a("Quoi ? Sous", "ch.xhtml")),
        (
            "fr",
            ' epub:type="division"',
            f'<hgroup epub:type="fulltitle"><p epub:type="title">Titre</p>{_SUB}</hgroup>',
            _a(f"Titre{_NB}: Sous", "ch.xhtml"),
        ),
        ("fr", "", f'<hgroup hidden=""><h2>Titre</h2>{_SUB}</hgroup>', _a(f"Titre{_NB}: Sous", "ch.xhtml")),
        (
            "fr",
            "",
            '<hgroup><p epub:type="title" xml:lang="la">Mare</p></hgroup>',
            _a("Mare", "ch.xhtml", ' xml:lang="la"'),
        ),
        (
            "fr",
            "",
            "<h2>Épigraphe IV</h2>",
            _a('Épigraphe <span epub:type="z3998:roman">IV</span>', "ch.xhtml"),
        ),
        ("en", "", "<h2>Epigraph IV</h2>", _a('Epigraph <span epub:type="z3998:roman">IV</span>', "ch.xhtml")),
    ],
    ids=[
        "roman",
        "roman-subtitle-fr",
        "roman-subtitle-en",
        "roman-foreign-subtitle",
        "ordinal",
        "ordinal-subtitle-fr",
        "ordinal-subtitle-en",
        "ordinal-label",
        "hgroup-title-only",
        "title-token",
        "part-subtitle-fr",
        "volume-subtitle-en",
        "part-punctuated-title",
        "fulltitle-hgroup",
        "hidden-subtitle",
        "title-language",
        "epigraph-fr",
        "epigraph-en",
    ],
)
def test_entry_text(tmp_path: Path, language: str, attrs: str, inner: str, expected: str) -> None:
    """Req 10.4, 11.3 to 11.13 and 11.16: the entry text of each heading form, in French and English."""
    project = _book(tmp_path, {"ch.xhtml": _doc(_chapter(inner, attrs))}, language=language)
    assert _toc(project) == expected


@pytest.mark.parametrize(
    "inner",
    ['<h2 epub:type="z3998:roman">ABC</h2>', '<hgroup><p epub:type="z3998:roman">ABC</p></hgroup>'],
    ids=["heading", "hgroup-child"],
)
def test_invalid_roman_numeral_is_refused(tmp_path: Path, inner: str) -> None:
    """Req 11.2: an invalid numeral is a BuildError naming the text and the file."""
    project = _book(tmp_path, {"roman.xhtml": _doc(_chapter(inner))})
    with pytest.raises(BuildError, match=r"roman\.xhtml") as error:
        rebuild_toc(project)
    assert "ABC" in str(error.value)


def test_empty_title_is_refused(tmp_path: Path) -> None:
    """Req 11.10: a heading with an empty title is a BuildError naming the file."""
    with pytest.raises(BuildError, match=r"empty\.xhtml"):
        rebuild_toc(_book(tmp_path, {"empty.xhtml": _doc(_chapter("<h2> </h2>"))}))


@pytest.mark.parametrize(("language", "text"), [("fr", "Page de titre"), ("en", "Titlepage")])
def test_title_page_gets_the_book_string_and_no_language(tmp_path: Path, language: str, text: str) -> None:
    """Req 11.14: every item of a title page file is titled by ``title-titlepage``, language dropped."""
    heading = '<hgroup><h1 epub:type="title" xml:lang="la">Liber</h1><p epub:type="subtitle">Sous</p></hgroup>'
    project = _book(
        tmp_path, {"titlepage.xhtml": _doc(_chapter(heading, ' epub:type="titlepage"'), _FRONT)}, language=language
    )
    assert _toc(project) == _a(text, "titlepage.xhtml")


@pytest.mark.parametrize(("language", "text"), [("fr", "Faux-titre"), ("en", "Half Title")])
def test_half_title_file_of_a_single_headingless_body(tmp_path: Path, language: str, text: str) -> None:
    """Req 11.15 and 12.3: the half title entry has the book string, and the body entry nests under it."""
    files = {
        "half.xhtml": _doc(_chapter("<p>x</p>", ' epub:type="halftitlepage"'), _FRONT, title="Autre"),
        "body.xhtml": _doc(_chapter("<p>x</p>"), title="Chapitre"),
    }
    assert _toc(_book(tmp_path, files, language=language)) == (
        f'<ol><li><a href="half.xhtml">{text}</a><ol><li><a href="body.xhtml">Chapitre</a></li></ol></li></ol>'
    )


def test_half_title_keeps_its_title_when_the_body_has_headings(tmp_path: Path) -> None:
    """Req 11.15: the book string applies only when the single body file has no heading."""
    files = {
        "half.xhtml": _doc(_chapter("<p>x</p>", ' epub:type="halftitlepage"'), _FRONT, title="Autre"),
        "body.xhtml": _doc(_chapter("<h2>Un</h2>")),
    }
    assert ">Autre<" in _toc(_book(tmp_path, files))


# Requirement 12: nesting


def test_half_title_raises_body_and_later_front_matter(tmp_path: Path) -> None:
    """Req 12.3: body entries and front matter entries after the half title go one level deeper."""
    files = {
        "a.xhtml": _doc(_chapter("<h2>Dédicace</h2>", ' epub:type="dedication"'), _FRONT),
        "b.xhtml": _doc(_chapter("<p>x</p>", ' epub:type="halftitlepage"'), _FRONT, title="Faux"),
        "c.xhtml": _doc(_chapter("<h2>Préface</h2>", ' epub:type="preface"'), _FRONT),
        "d.xhtml": _doc(_chapter("<h2>Un</h2>")),
    }
    assert _toc(_book(tmp_path, files)) == (
        '<ol><li><a href="a.xhtml">Dédicace</a></li><li><a href="b.xhtml">Faux</a>'
        '<ol><li><a href="c.xhtml">Préface</a></li><li><a href="d.xhtml">Un</a></li></ol></li></ol>'
    )


def test_data_parent_chain_sets_the_levels(tmp_path: Path) -> None:
    """Req 12.2: a ``data-parent`` chain adds up the levels; an unknown parent gives the base level."""
    files = {
        "a.xhtml": _doc(_chapter("<h2>Partie</h2>", ' id="p1" epub:type="part"')),
        "b.xhtml": _doc(_chapter("<h2>Chap</h2>", ' id="c1" data-parent="p1"')),
        "c.xhtml": _doc(_chapter("<h2>Sec</h2>", ' id="s1" data-parent="c1"')),
        "d.xhtml": _doc(_chapter("<h2>D</h2>", ' data-parent="ghost"')),
    }
    assert _toc(_book(tmp_path, files)) == (
        '<ol><li><a href="a.xhtml">Partie</a><ol><li><a href="b.xhtml">Chap</a>'
        '<ol><li><a href="c.xhtml">Sec</a></li></ol></li></ol></li><li><a href="d.xhtml">D</a></li></ol>'
    )


def test_no_entry_is_refused(tmp_path: Path) -> None:
    """Req 12.5: a spine with nothing but the Toc_File is a BuildError."""
    with pytest.raises(BuildError, match="nothing to list"):
        rebuild_toc(_book(tmp_path, {}))


# Requirement 13: landmarks


def test_file_without_section_is_refused(tmp_path: Path) -> None:
    """Req 13.1: a Spine_File whose body has no ``section``, ``article`` or ``nav`` child is a BuildError."""
    with pytest.raises(BuildError, match=r"plain\.xhtml"):
        rebuild_toc(_book(tmp_path, {"plain.xhtml": _doc("<p>x</p>")}))


def test_landmarks_of_a_french_book(tmp_path: Path) -> None:
    """Req 13.2 to 13.7: title page, first body file with the work title, then back matter by Title_Element."""
    files = {
        "titlepage.xhtml": _doc(_chapter("<h1>Livre</h1>", ' epub:type="titlepage"'), _FRONT),
        "b1.xhtml": _doc(_chapter("<h2>Un</h2>", ' epub:type="chapter"'), ' epub:type="bodymatter"'),
        "b2.xhtml": _doc(_chapter("<h2>Deux</h2>", ' epub:type="chapter"'), ' epub:type="bodymatter"'),
        "preface.xhtml": _doc(_chapter("<h2>P</h2>", ' epub:type="preface"'), _FRONT),
        "endnotes.xhtml": _doc(_chapter("<h2>N</h2>", ' epub:type="endnotes"'), _BACK, title="Notes de fin"),
    }
    assert _lists(_book(tmp_path, files))[1] == (
        '<ol><li><a href="titlepage.xhtml" epub:type="titlepage">Page de titre</a></li>'
        '<li><a href="b1.xhtml" epub:type="bodymatter">Titre</a></li>'
        '<li><a href="endnotes.xhtml" epub:type="backmatter endnotes">Notes de fin</a></li></ol>'
    )
