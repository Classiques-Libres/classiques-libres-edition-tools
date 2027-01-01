# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property tests for clet.lib.spine_generator."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from helpers import make_project, snapshot
from hypothesis import given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.errors import BuildError
from clet.lib.manifest_generator import generate_manifest
from clet.lib.opf_project import OPF_NS, load_project, natural_key
from clet.lib.spine_generator import generate_spine, rebuild_spine

if TYPE_CHECKING:
    from clet.lib.xml_io import Element

_XHTML_NS = "http://www.w3.org/1999/xhtml"
_EPUB_NS = "http://www.idpf.org/2007/ops"
_KINDS = ("titlepage", "halftitlepage", "prologue", "chapter", "appendix", "imprint", "colophon", "loi")


@dataclass(frozen=True)
class _Page:
    """A generated XHTML file."""

    name: str
    content: str
    in_spine: bool


@st.composite
def _page(draw: st.DrawFn, index: int) -> _Page:
    """Draw one XHTML file with a matter, an optional section kind and an optional ``toc`` nav."""
    matter = draw(st.sampled_from(["frontmatter", "bodymatter", "backmatter", ""]))
    kind = draw(st.sampled_from(("", *_KINDS)))
    toc = draw(st.booleans())
    directory = draw(st.sampled_from(["", "text/", "text/sub/"]))
    attribute = f' epub:type="{matter}"' if matter else ""
    body = f'<section epub:type="{kind}"><p>x</p></section>' if kind else "<p>x</p>"
    if toc:
        body += '<nav epub:type="landmarks toc"><ol/></nav>'
    content = f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><body{attribute}>{body}</body></html>'
    return _Page(f"{directory}f{index}.xhtml", content, not toc)


@st.composite
def _pages(draw: st.DrawFn) -> list[_Page]:
    """Draw pages with unique file names."""
    return [draw(_page(index)) for index in range(draw(st.integers(0, 10)))]


def _idrefs(pages: list[_Page]) -> list[str]:
    """Generate the spine of a project holding ``pages`` in the given creation order, and return its ``idref`` list."""
    with tempfile.TemporaryDirectory() as tmp:
        root = make_project(Path(tmp), {page.name: page.content for page in pages})
        spine = generate_spine(load_project(root))
    assert all(
        itemref.tag == f"{{{OPF_NS}}}itemref" and dict(itemref.attrib) == {"idref": itemref.get("idref")}
        for itemref in spine
    )
    return [str(itemref.get("idref")) for itemref in spine]


# Feature: build-commands, Property 8: Spine grouping and completeness
# **Validates: Requirements 8.1, 8.2, 8.3, 8.7, 8.8, 8.10**
@settings(max_examples=100, deadline=None)
@given(pages=_pages(), data=st.data())
def test_spine_grouping_and_completeness(pages: list[_Page], data: st.DataObject) -> None:
    """Every file without a toc nav appears once, with only ``idref``, whatever the creation order."""
    shuffled = data.draw(st.permutations(pages))
    first = _idrefs(pages)
    assert sorted(first) == sorted(Path(page.name).name for page in pages if page.in_spine)
    assert first == _idrefs(shuffled)


_FRONT_ORDER = (
    "titlepage",
    "dedication",
    "preamble",
    "introduction",
    "foreword",
    "preface",
    "epigraph",
    "z3998:dramatis-personae",
)
_BACK_ORDER = ("afterword", "appendix", "glossary", "endnotes", "loi")
_BACK_LAST = ("imprint", "colophon", "copyright-page")
_OTHER_KINDS = ("chapter", "part", "prologue", "acknowledgments")


# Feature: build-commands, Property 9: Fixed-kind ordering
# **Validates: Requirements 8.4, 8.5, 8.6**
@settings(max_examples=100, deadline=None)
@given(
    kinds=st.lists(
        st.tuples(
            st.sampled_from(["frontmatter", "bodymatter", "backmatter"]),
            st.sampled_from(("", *_FRONT_ORDER, *_BACK_ORDER, *_BACK_LAST, "halftitlepage", *_OTHER_KINDS)),
        ),
        max_size=14,
    ),
    data=st.data(),
)
def test_spine_fixed_kind_ordering(kinds: list[tuple[str, str]], data: st.DataObject) -> None:
    """Fixed kinds lead (front, back) or trail (halftitlepage, imprint...), the rest sorted by name, prologue first."""
    files = [(f"f{index:02d}.xhtml", matter, kind) for index, (matter, kind) in enumerate(kinds)]
    pages = [
        _Page(
            name,
            f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><body epub:type="{matter}">'
            + (f'<section epub:type="{kind}"><p>x</p></section>' if kind else "<p>x</p>")
            + "</body></html>",
            True,
        )
        for name, matter, kind in files
    ]
    group = {m: [(n, k) for n, mm, k in files if mm == m] for m in ("frontmatter", "bodymatter", "backmatter")}
    front = (
        [n for kind in _FRONT_ORDER for n, k in sorted(group["frontmatter"]) if k == kind]
        + sorted(n for n, k in group["frontmatter"] if k not in _FRONT_ORDER and k != "halftitlepage")
        + sorted(n for n, k in group["frontmatter"] if k == "halftitlepage")
    )
    body = sorted(n for n, k in group["bodymatter"] if k == "prologue") + sorted(
        n for n, k in group["bodymatter"] if k != "prologue"
    )
    back = (
        [n for kind in _BACK_ORDER for n, k in sorted(group["backmatter"]) if k == kind]
        + sorted(n for n, k in group["backmatter"] if k not in (*_BACK_ORDER, *_BACK_LAST))
        + [n for kind in _BACK_LAST for n, k in sorted(group["backmatter"]) if k == kind]
    )
    assert _idrefs(data.draw(st.permutations(pages))) == front + body + back


def _body_page(index: int, parent: str | None, *, with_id: bool = True) -> _Page:
    """Build a body matter page whose first body child carries ``id`` and, optionally, ``data-parent``."""
    attributes = (f' id="i{index}"' if with_id else "") + (f' data-parent="{parent}"' if parent else "")
    content = (
        f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><body epub:type="bodymatter">'
        f"<section{attributes}><p>x</p></section></body></html>"
    )
    return _Page(f"f{index}.xhtml", content, True)


# Feature: build-commands, Property 10: Body matter hierarchy
# **Validates: Requirements 9.1, 9.2, 9.3, 9.4**
@settings(max_examples=100, deadline=None)
@given(
    links=st.lists(st.one_of(st.none(), st.just("lost"), st.integers(0, 11)), max_size=12),
    data=st.data(),
)
def test_spine_body_hierarchy(links: list[str | int | None], data: st.DataObject) -> None:
    """Files follow their parent chain in Natural_Order of Sort_Keys; an unknown parent ends the chain."""
    parents: dict[int, str | None] = {}
    for index, link in enumerate(links):
        if isinstance(link, int):
            link = index - 1 - link % index if index else None  # an earlier file, so no cycle
        parents[index] = f"i{link}" if isinstance(link, int) else link
    pages = [_body_page(index, parent) for index, parent in parents.items()]

    def key(index: int) -> str:
        parent = parents[index]
        if parent is None:
            return f"f{index}.xhtml"
        chain = [f"i{index}"]
        while parent is not None:
            chain.append(parent)
            parent = parents.get(int(parent[1:])) if parent[1:].isdigit() else None
        return "/".join(reversed(chain))

    expected = sorted(parents, key=lambda i: (natural_key(key(i)), natural_key(f"f{i}.xhtml")))
    assert _idrefs(data.draw(st.permutations(pages))) == [f"f{i}.xhtml" for i in expected]


# Feature: build-commands, Property 10: Body matter hierarchy
# **Validates: Requirements 9.3**
@settings(max_examples=50, deadline=None)
@given(size=st.integers(1, 6), tail=st.integers(0, 3))
def test_spine_body_hierarchy_cycle(size: int, tail: int) -> None:
    """A ``data-parent`` loop raises a BuildError naming a file of the loop and the repeated id."""
    loop = [_body_page(i, f"i{(i + 1) % size}") for i in range(size)]
    pages = loop + [_body_page(size + i, f"i{size + i - 1}") for i in range(tail)]
    with tempfile.TemporaryDirectory() as tmp:
        root = make_project(Path(tmp), {page.name: page.content for page in pages})
        with pytest.raises(BuildError) as error:
            generate_spine(load_project(root))
    message = str(error.value)
    assert any(page.name in message for page in pages)
    assert any(f"i{i}" in message for i in range(size))


# Feature: build-commands, Property 11: Duplicate file names are rejected
# **Validates: Requirements 6.13, 8.9**
@settings(max_examples=50, deadline=None)
@given(
    stem=st.from_regex(r"[a-z][a-z0-9]{0,6}", fullmatch=True),
    directories=st.lists(st.sampled_from(["", "a/", "b/", "a/c/", "d/e/"]), min_size=2, max_size=4, unique=True),
    others=st.integers(0, 3),
)
def test_duplicate_file_names_rejected(stem: str, directories: list[str], others: int) -> None:
    """Same-named XHTML files in different directories make both generators raise, naming two of the files."""
    page = _Page(f"{stem}.xhtml", _body_page(0, None).content, True)
    duplicates = [f"{directory}{page.name}" for directory in directories]
    files: dict[str, str | bytes] = dict.fromkeys(duplicates, page.content)
    files.update({f"other{i}.xhtml": page.content for i in range(others)})
    with tempfile.TemporaryDirectory() as tmp:
        project = load_project(make_project(Path(tmp), files))
        for generate in (generate_manifest, generate_spine):
            with pytest.raises(BuildError) as error:
                generate(project)
            assert sum(name in str(error.value) for name in duplicates) >= 2


_OTHER_CHILDREN = {
    "bindings": '<bindings><mediaType media-type="x" handler="y"/></bindings>',
    "collection": '<collection id="c"><link href="x"/></collection>',
    "metadata": '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>T</dc:title></metadata>',
    "manifest": '<manifest><item id="old" href="old.css" media-type="text/css"/></manifest>',
}


@st.composite
def _old_spine(draw: st.DrawFn) -> str:
    """Draw a ``spine`` with extra attributes and ``itemref`` elements with extra attributes, some stale or repeated."""
    attributes = "".join(
        f' {name}="{draw(st.sampled_from(["a", "b"]))}"'
        for name in draw(st.lists(st.sampled_from(["id", "toc", "page-progression-direction"]), unique=True))
    )
    refs = "".join(
        f'<itemref idref="{draw(st.sampled_from(["f0.xhtml", "f1.xhtml", "f2.xhtml", "gone.xhtml"]))}"'
        + "".join(
            f' {name}="{draw(st.sampled_from(["no", "x"]))}"'
            for name in draw(st.lists(st.sampled_from(["linear", "id", "properties"]), unique=True))
        )
        + "/>"
        for _ in range(draw(st.integers(0, 4)))
    )
    return f"<spine{attributes}>{refs}</spine>"


@st.composite
def _spine_package(draw: st.DrawFn) -> list[str]:
    """Draw the ordered children of a ``package``: 0 to 3 spines and manifests, at most one metadata, some others."""
    names = draw(st.lists(st.sampled_from(["manifest", "spine", "bindings", "collection"]), max_size=6))
    if draw(st.booleans()):
        names.insert(draw(st.integers(0, len(names))), "metadata")
    return [draw(_old_spine()) if name == "spine" else _OTHER_CHILDREN[name] for name in names]


def _shape(element: Element) -> tuple[object, ...]:
    """Reduce an element to its tag, attributes, stripped text and children, ignoring formatting whitespace."""
    return (
        element.tag,
        tuple(sorted(element.attrib.items())),
        (element.text or "").strip(),
        tuple(_shape(child) for child in element),
    )


def _carried(generated: Element, old: Element) -> tuple[object, ...]:
    """Expected shape of a replaced spine: old attributes on it, first old extras of the same idref on each itemref."""
    extras: dict[str, dict[str, str]] = {}
    for ref in old:
        extras.setdefault(str(ref.get("idref")), {str(k): str(v) for k, v in ref.attrib.items()})
    return (
        generated.tag,
        tuple(sorted({**generated.attrib, **old.attrib}.items())),
        "",
        tuple(
            (
                ref.tag,
                tuple(sorted({**extras.get(str(ref.get("idref")), {}), "idref": ref.get("idref")}.items())),
                "",
                (),
            )
            for ref in generated
        ),
    )


# Feature: build-commands, Property 12: Spine splice and idempotence
# **Validates: Requirements 9.5, 9.6, 9.7, 9.8**
@settings(max_examples=100, deadline=None)
@given(children=_spine_package())
def test_spine_splice_and_idempotence(children: list[str]) -> None:
    """Each spine is replaced in place carrying its attributes (or one is inserted), the rest is unchanged."""
    head = '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
    with tempfile.TemporaryDirectory() as tmp:
        root = make_project(Path(tmp), {f"f{i}.xhtml": _body_page(i, None).content for i in range(3)})
        opf = root / "src" / "epub" / "content.opf"
        opf.write_text(head + "".join(children) + "</package>\n", encoding="utf-8")
        before = {k: v for k, v in snapshot(root).items() if not k.endswith("content.opf")}
        original = etree.fromstring(opf.read_bytes())
        generated = generate_spine(load_project(root))

        built = rebuild_spine(load_project(root))
        assert built.output is not None
        assert built.output.path == opf
        opf.write_bytes(built.output.data)
        result = etree.fromstring(opf.read_bytes())
        assert {k: v for k, v in snapshot(root).items() if not k.endswith("content.opf")} == before

        spine_tag = f"{{{OPF_NS}}}spine"
        expected = [_carried(generated, child) if child.tag == spine_tag else _shape(child) for child in original]
        if not any(child.tag == spine_tag for child in original):
            names = [etree.QName(child).localname for child in original]
            index = (
                names.index("manifest") + 1
                if "manifest" in names
                else names.index("metadata") + 1
                if "metadata" in names
                else len(names)
            )
            expected.insert(index, _shape(generated))
        assert [_shape(child) for child in result] == expected

        written = opf.read_bytes()
        again = rebuild_spine(load_project(root))
        assert again.output is None
        assert opf.read_bytes() == written
