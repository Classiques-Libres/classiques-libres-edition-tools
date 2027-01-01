# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property tests for clet.lib.toc_generator."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import TYPE_CHECKING

from helpers import make, make_project
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.lib.opf_project import load_project
from clet.lib.title_generator import separator
from clet.lib.toc_generator import rebuild_toc
from clet.lib.xml_io import XML_LANG

if TYPE_CHECKING:
    from pathlib import Path

    from clet.lib.xml_io import Element

_XHTML_NS = "http://www.w3.org/1999/xhtml"
_EPUB_NS = "http://www.idpf.org/2007/ops"
_XHTML = f"{{{_XHTML_NS}}}"
_DIRECTORIES = ("", "text/", "text/sub/")
_counter = itertools.count()


@dataclass(frozen=True)
class _Block:
    """One heading inside a chain of ``depth`` nested sections; ``ids[k]`` tells whether section ``k`` has an id."""

    depth: int
    ids: tuple[bool, ...]


@dataclass(frozen=True)
class _File:
    """A generated spine file."""

    name: str
    matter: str
    half: bool
    blocks: tuple[_Block, ...]
    parent: str


def _section_id(file: int, block: int, section: int) -> str:
    """Return the deterministic id of a section."""
    return f"s{file}x{block}x{section}"


@st.composite
def _block(draw: st.DrawFn) -> _Block:
    """Draw a heading depth and which of its sections have an id."""
    depth = draw(st.integers(0, 3))
    return _Block(depth, tuple(draw(st.booleans()) for _ in range(depth)))


@st.composite
def _files(draw: st.DrawFn) -> list[_File]:
    """Draw spine files; files without blocks have no heading, and ``data-parent`` targets earlier section ids."""
    files: list[_File] = []
    earlier: list[str] = []
    for index in range(draw(st.integers(1, 5))):
        matter = draw(st.sampled_from(["front", "body", "back"]))
        half = matter == "front" and draw(st.booleans())
        blocks = (_Block(1, (draw(st.booleans()),)),) if half else tuple(draw(st.lists(_block(), max_size=4)))
        parent = draw(st.sampled_from(["", "unknown", *earlier]))
        name = f"{draw(st.sampled_from(_DIRECTORIES))}f{index}.xhtml"
        files.append(_File(name, matter, half, blocks, parent))
        earlier += [
            _section_id(index, j, k) for j, block in enumerate(blocks) for k, has_id in enumerate(block.ids) if has_id
        ]
    return files


def _render(index: int, file: _File, first_title: int) -> str:
    """Write one XHTML file: a prefix section (carrying ``data-parent``), then one section chain per heading."""
    parent = f' data-parent="{file.parent}"' if file.parent else ""
    body = f"<section><p{parent}>x</p></section>"
    for j, block in enumerate(file.blocks):
        attributes = [
            (f' id="{_section_id(index, j, k)}"' if has_id else "")
            + (' epub:type="halftitlepage"' if file.half and k == 0 else "")
            for k, has_id in enumerate(block.ids)
        ]
        body += "".join(f"<section{a}>" for a in attributes)
        body += f"<h2>T{first_title + j}</h2>" + "</section>" * block.depth
    kind = {"front": ' epub:type="frontmatter"', "back": ' epub:type="backmatter"', "body": ""}[file.matter]
    return (
        f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><head><title>F{index}</title></head>'
        f"<body{kind}>{body}</body></html>"
    )


def _project(root: Path, files: list[_File], language: str = "fr") -> None:
    """Write the project: spine files, a Toc_File with two empty ``nav`` and a package file listing them all."""
    titles = itertools.accumulate((len(f.blocks) for f in files), initial=0)
    contents = {f.name: _render(i, f, first) for i, (f, first) in enumerate(zip(files, titles, strict=False))}
    contents["toc.xhtml"] = (
        f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><head><title>Toc</title></head><body>'
        '<nav epub:type="toc"><ol><li><a href="x">x</a></li></ol></nav><nav epub:type="landmarks"><ol/></nav>'
        "</body></html>"
    )
    make_project(root, dict[str, str | bytes](contents))
    items = "".join(
        f'<item id="f{i}" href="{f.name}" media-type="application/xhtml+xml"/>' for i, f in enumerate(files)
    )
    itemrefs = "".join(f'<itemref idref="f{i}"/>' for i in range(len(files)))
    make(
        root / "src" / "epub",
        "content.opf",
        '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:language>{language}</dc:language>'
        "<dc:title>Titre</dc:title></metadata><manifest>"
        f'<item id="toc" href="toc.xhtml" media-type="application/xhtml+xml" properties="nav"/>{items}'
        f"</manifest><spine>{itemrefs}</spine></package>\n",
    )


@dataclass(frozen=True)
class _Entry:
    """What one ToC entry must be."""

    href: str
    level: int
    text: str


def _expected(files: list[_File]) -> list[_Entry]:
    """Compute the entries of Requirements 10.4, 10.5, 10.8 and 12.1 to 12.3 straight from the generated files."""
    single_body = sum(f.matter == "body" for f in files) == 1
    known: dict[str, int] = {}
    entries: list[_Entry] = []
    owners: list[_File] = []
    title = 0
    for i, file in enumerate(files):
        blocks = file.blocks or (None,)
        for j, block in enumerate(blocks):
            ids = [_section_id(i, j, k) for k, has_id in enumerate(block.ids) if has_id] if block else []
            anchor = ids[-1] if ids else ""
            base = max(block.depth, 1) if block else 1
            level = known[file.parent] + base if file.parent in known else base
            if anchor:
                known[anchor] = level
            shown = anchor if anchor and (j > 0 or single_body) else ""
            text = f"T{title}" if block else f"F{i}"
            title += block is not None
            entries.append(_Entry(file.name + (f"#{shown}" if shown else ""), level, text))
            owners.append(file)
    halves = [n for n, owner in enumerate(owners) if owner.half]
    return [
        _Entry(
            e.href,
            e.level + int(bool(halves) and (o.matter == "body" or (o.matter == "front" and n > halves[-1]))),
            e.text,
        )
        for n, (e, o) in enumerate(zip(entries, owners, strict=True))
    ]


def _flatten(ol: Element) -> list[tuple[int, Element]]:
    """Flatten a nested ``ol`` into ``(depth, a)`` pairs, checking each ``li`` is ``a`` then an optional ``ol``."""
    flat: list[tuple[int, Element]] = []

    def walk(current: Element, depth: int) -> None:
        assert len(current) > 0
        for li in current:
            assert li.tag == f"{_XHTML}li"
            children = list(li)
            assert children[0].tag == f"{_XHTML}a"
            assert len(children) <= 2
            flat.append((depth, children[0]))
            if len(children) == 2:
                assert children[1].tag == f"{_XHTML}ol"
                walk(children[1], depth + 1)

    walk(ol, 0)
    return flat


def _depths(levels: list[int]) -> list[int]:
    """Nesting depth of each entry: one deeper for a greater level, as many up as the difference for a smaller one."""
    depth, previous = 0, levels[0]
    depths: list[int] = []
    for level in levels:
        depth = depth + 1 if level > previous else max(0, depth - (previous - level))
        depths.append(depth)
        previous = level
    return depths


# Feature: build-commands, Property 13: ToC items, hrefs and nesting
# **Validates: Requirements 10.4, 10.8, 12.1, 12.2, 12.3, 12.4, 12.6**
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(files=_files())
def test_toc_items_hrefs_and_nesting(tmp_path: Path, files: list[_File]) -> None:
    """Entries come in spine and document order with the expected href and nesting, in balanced ``ol``/``li``."""
    root = tmp_path / f"p{next(_counter)}"
    _project(root, files)
    output = rebuild_toc(load_project(root)).output
    assert output is not None
    nav = etree.fromstring(output.data).find(f".//{_XHTML}nav")
    assert nav is not None
    ols = [c for c in nav if c.tag == f"{_XHTML}ol"]
    assert len(ols) == 1
    flat = _flatten(ols[0])

    expected = _expected(files)
    assert [a.get("href") for _depth, a in flat] == [e.href for e in expected]
    assert [d for d, _a in flat] == _depths([e.level for e in expected])
    assert all(depth <= previous + 1 for (previous, _a), (depth, _b) in itertools.pairwise(flat))
    if not any(f.half for f in files):  # a half title file gets its text from the book strings (Req 11.15)
        assert [etree.tostring(a, method="text", encoding="unicode", with_tail=False) for _depth, a in flat] == [
            e.text for e in expected
        ]


_KINDS = (
    "roman",
    "roman_sub",
    "ordinal",
    "ordinal_sub",
    "title",
    "title_lang",
    "plain_sub",
    "hidden_sub",
    "part_sub",
)
_WORD = st.text("abcdefghij", min_size=1, max_size=6)


def _heading_html(kind: str, title: str, numeral: str, sub: str, lang: str | None) -> str:
    """Write the section holding the heading of one entry kind."""
    sub_lang = f' xml:lang="{lang}"' if lang else ""
    subtitle = f'<p epub:type="subtitle"{sub_lang}>{sub}</p>'
    match kind:
        case "roman":
            return f'<section><h2 epub:type="z3998:roman">{numeral}</h2></section>'
        case "roman_sub":
            return f'<section><hgroup><p epub:type="z3998:roman">{numeral}</p>{subtitle}</hgroup></section>'
        case "ordinal":
            return f'<section><h2 epub:type="z3998:ordinal">{title}</h2></section>'
        case "ordinal_sub":
            return f'<section><hgroup><p epub:type="z3998:ordinal">{title}</p>{subtitle}</hgroup></section>'
        case "title":
            return f'<section><h2 epub:type="title">{title}</h2></section>'
        case "title_lang":
            return f'<section><hgroup><h2 epub:type="title" xml:lang="la">{title}</h2></hgroup></section>'
        case "plain_sub":
            return f"<section><hgroup><h2>{title}</h2>{subtitle}</hgroup></section>"
        case "hidden_sub":
            return f'<section><hgroup hidden="hidden"><h2>{title}</h2>{subtitle}</hgroup></section>'
        case _:
            return f'<section epub:type="part"><hgroup><h2>{title}</h2>{subtitle}</hgroup></section>'


# Feature: build-commands, Property 14: ToC entry text
# **Validates: Requirements 11.1, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9, 11.11, 11.12, 11.13, 15.4**
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    kind=st.sampled_from(_KINDS),
    language=st.sampled_from(["fr", "en"]),
    words=st.tuples(_WORD, _WORD, _WORD),
    numeral=st.sampled_from(["I", "IV", "IX", "XII", "XL"]),
    br=st.booleans(),
    note=st.booleans(),
    end=st.sampled_from(["", "."]),
    lang=st.sampled_from([None, "la", "de"]),
)
def test_toc_entry_text(
    tmp_path: Path,
    kind: str,
    language: str,
    words: tuple[str, str, str],
    numeral: str,
    br: bool,
    note: bool,
    end: str,
    lang: str | None,
) -> None:
    """The ``a`` element has the form of Requirement 11.11 and 11.12, without ``noteref`` or ``br``."""
    first, second, sub = words
    html = first + ("<br/>" if br else " ") + second + ('<a epub:type="noteref" href="#n1">1</a>' if note else "") + end
    root = tmp_path / f"p{next(_counter)}"
    _project(root, [_File("f0.xhtml", "body", False, (), "")], language)
    body = _heading_html(kind, html, numeral, sub, lang)
    make(
        root / "src" / "epub",
        "f0.xhtml",
        f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><head><title>F</title></head><body>{body}</body></html>',
    )
    output = rebuild_toc(load_project(root)).output
    assert output is not None
    nav = etree.fromstring(output.data).find(f".//{_XHTML}nav")
    assert nav is not None
    entries = list(nav.iter(f"{{{_XHTML_NS}}}a"))
    assert len(entries) == 1
    entry = entries[0]

    title = f"{first} {second}{end}"
    joined = " " if end else separator(language)
    roman_type = f"{{{_EPUB_NS}}}type"
    sub_lang = lang if kind in {"roman_sub", "ordinal_sub"} else None
    match kind:
        case "roman":
            expected, a_lang = numeral, None
            assert entry.get(roman_type) == "z3998:roman"
            assert len(entry) == 0
        case "roman_sub":
            expected, a_lang = numeral + separator(language) + sub, None
            assert entry.get(roman_type) is None
            assert entry[0].tag == f"{_XHTML}span"
            assert entry[0].get(roman_type) == "z3998:roman"
            assert entry[0].text == numeral
        case "ordinal_sub" | "hidden_sub" | "part_sub":
            expected, a_lang = title + joined + sub, None
        case "title_lang":
            expected, a_lang = title, "la"
        case _:  # ordinal, title, plain_sub (a subtitle without hidden, ordinal or part is dropped)
            expected, a_lang = title, None
    assert etree.tostring(entry, method="text", encoding="unicode", with_tail=False) == expected
    assert entry.get(XML_LANG) == a_lang
    spans = [s for s in entry.iter(f"{_XHTML}span") if s.get(XML_LANG)]
    assert [s.get(XML_LANG) for s in spans] == ([sub_lang] if sub_lang else [])
    assert not list(entry.iter(f"{_XHTML}br"))
    assert all("noteref" not in (e.get(roman_type) or "") for e in entry.iter(etree.Element))


_TOKENS = ("titlepage", "loi", "endnotes", "bibliography", "glossary", "index", "chapter", "frontmatter", "bodymatter")
_MATTER_TOKENS = ("frontmatter", "bodymatter", "backmatter")
_BACK_TOKENS = {"loi", "endnotes", "bibliography", "glossary", "index"}


@dataclass(frozen=True)
class _Candidate:
    """A generated landmark candidate: types on the ``body``, on its first ``section``, and on a later ``section``."""

    body: tuple[str, ...]
    first: tuple[str, ...]
    extra: tuple[str, ...]
    title: str


_CANDIDATE = st.builds(
    _Candidate,
    body=st.lists(st.sampled_from(_MATTER_TOKENS), unique=True, max_size=2).map(tuple),
    first=st.lists(st.sampled_from(_TOKENS), unique=True, max_size=3).map(tuple),
    extra=st.lists(st.sampled_from(_TOKENS), unique=True, max_size=2).map(tuple),
    title=st.sampled_from(["", "Aa", "Bb cc"]),
)


def _expected_landmarks(candidates: list[_Candidate]) -> list[tuple[str, str, str]]:
    """Compute ``(epub:type, href, text)`` of Requirements 13.2 to 13.7 straight from the candidates."""
    titles: list[tuple[str, str, str]] = []
    bodies: list[tuple[str, str, str]] = []
    backs: list[tuple[str, str, str]] = []
    for i, c in enumerate(candidates):
        # the tool reads the normalized tree, where epub:type tokens are sorted (colon-free first, then case-folded)
        types = tuple(sorted(c.first or c.body, key=lambda s: (":" in s, s.casefold(), s)))
        if not types or (len(types) == 1 and types[0] in _MATTER_TOKENS):
            continue
        cleaned = " ".join(t for t in types if t not in _MATTER_TOKENS)
        href = f"f{i}.xhtml"
        if "titlepage" in types:
            titles.append(("titlepage", href, "Page de titre"))
        elif "bodymatter" in {*c.body, *c.first, *c.extra}:
            bodies.append(("bodymatter", href, "Titre"))
        elif "frontmatter" not in c.body and "backmatter" in c.body and _BACK_TOKENS & set(types):
            backs.append((f"backmatter {cleaned}", href, c.title or cleaned[:1].upper() + cleaned[1:]))
    return titles + bodies[:1] + backs


# Feature: build-commands, Property 15: Landmark selection
# **Validates: Requirements 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 13.7**
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(candidates=st.lists(_CANDIDATE, min_size=1, max_size=6))
def test_landmark_selection(tmp_path: Path, candidates: list[_Candidate]) -> None:
    """The landmarks list holds the title pages, the first body file and the reference back matter files."""
    root = tmp_path / f"p{next(_counter)}"
    _project(root, [_File(f"f{i}.xhtml", "body", False, (), "") for i in range(len(candidates))])
    for i, c in enumerate(candidates):
        body_type = f' epub:type="{" ".join(c.body)}"' if c.body else ""
        first_type = f' epub:type="{" ".join(c.first)}"' if c.first else ""
        extra = f'<section epub:type="{" ".join(c.extra)}"><p>y</p></section>' if c.extra else ""
        title = f"<title>{c.title}</title>" if c.title else ""  # the ToC then takes its text from the heading
        make(
            root / "src" / "epub",
            f"f{i}.xhtml",
            f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><head>{title}</head>'
            f"<body{body_type}><p>x</p><section{first_type}><h2>H</h2></section>{extra}</body></html>",
        )
    output = rebuild_toc(load_project(root)).output
    assert output is not None
    navs = list(etree.fromstring(output.data).iter(f"{_XHTML}nav"))
    links = [(a.get(f"{{{_EPUB_NS}}}type"), a.get("href"), a.text) for a in navs[1].iter(f"{_XHTML}a")]
    assert links == _expected_landmarks(candidates)


_HEAD_EXTRA = ('<meta charset="utf-8"/>', '<link rel="stylesheet" href="a.css"/>', "<style>p { }</style>", "<!-- c -->")
_ROOT_ATTRIBUTES = ("", ' lang="fr"', ' xml:lang="fr" class="x" id="r"')
_BEFORE = ("", "<h2>Titre</h2>", "<p>intro</p>")
_OLD_LIST = ("", '<ol><li><a href="x">x</a></li></ol>', "<ol/>", "<ol/><ol><li>y</li></ol>")
_AFTER = ("", "<p>fin</p>", "<!-- z -->")


@st.composite
def _toc_file(draw: st.DrawFn) -> str:
    """Draw a Toc_File: extra head content, root attributes, and stray content around the lists of two ``nav``."""
    epub = draw(st.booleans())
    declaration = f' xmlns:epub="{_EPUB_NS}"' if epub else ""
    kinds = ("toc", "landmarks")
    navs = "".join(
        draw(st.sampled_from(("<p>avant</p>", "")))
        + f"<nav{f' epub:type="{kind}"' if epub else ''}>"
        + draw(st.sampled_from(_BEFORE))
        + draw(st.sampled_from(_OLD_LIST))
        + draw(st.sampled_from(_AFTER))
        + "</nav>"
        for kind in kinds
    )
    third = draw(st.sampled_from(("", '<nav><ol><li><a href="z">z</a></li></ol></nav>')))
    head = "".join(draw(st.lists(st.sampled_from(_HEAD_EXTRA), max_size=3)))
    attributes = draw(st.sampled_from(_ROOT_ATTRIBUTES))
    return (
        f'<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="{_XHTML_NS}"{declaration}{attributes}>'
        f"<head><title>Toc</title>{head}</head><body>{navs}{third}</body></html>\n"
    )


def _without_lists(root: Element) -> tuple[object, ...]:
    """Describe a tree, whitespace ignored, without the ``ol`` children of its first two ``nav``."""
    navs = list(root.iter(f"{_XHTML}nav"))[:2]

    def describe(node: Element) -> tuple[object, ...]:
        if node.tag is etree.Comment:
            return ("comment", " ".join((node.text or "").split()))
        children = [describe(c) for c in node if not (node in navs and c.tag == f"{_XHTML}ol")]
        return (node.tag, sorted(node.attrib.items()), " ".join((node.text or "").split()), children)

    return describe(root)


def _snapshot(root: Path) -> dict[str, bytes]:
    """Read every file of a project."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


# Feature: build-commands, Property 16: ToC splice and idempotence
# **Validates: Requirements 14.1, 14.2, 14.4, 14.5**
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(toc=_toc_file(), title_page=st.booleans())
def test_toc_splice_and_idempotence(tmp_path: Path, toc: str, title_page: bool) -> None:
    """Only the first two ``nav`` lists change, ``xmlns:epub`` is bound once, and a second run changes nothing."""
    root = tmp_path / f"p{next(_counter)}"
    _project(root, [_File("f0.xhtml", "body", False, (), "")])
    directory = root / "src" / "epub"
    make(directory, "toc.xhtml", toc)
    if title_page:
        make(
            directory,
            "f0.xhtml",
            f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><head><title>F</title></head>'
            '<body><section epub:type="titlepage"><h2>T</h2></section></body></html>',
        )
    before = _snapshot(root)
    output = rebuild_toc(load_project(root)).output
    assert _snapshot(root) == before  # nothing is written by the generator

    written = before["src/epub/toc.xhtml"] if output is None else output.data
    if output is not None:
        assert output.path == directory / "toc.xhtml"
    result = etree.fromstring(written)
    navs = list(result.iter(f"{_XHTML}nav"))[:2]
    assert [len([c for c in nav if c.tag == f"{_XHTML}ol"]) for nav in navs] == [1, 1]
    assert _without_lists(result) == _without_lists(etree.fromstring(toc.encode()))
    if any(f"{{{_EPUB_NS}}}type" in e.attrib for e in result.iter(etree.Element)):
        assert result.nsmap.get("epub") == _EPUB_NS
        assert written.decode().count("xmlns:epub=") == 1

    (directory / "toc.xhtml").write_bytes(written)
    again = _snapshot(root)
    assert rebuild_toc(load_project(root)).output is None
    assert _snapshot(root) == again
