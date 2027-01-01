# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property tests for clet.lib.manifest_generator."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from helpers import make_project, snapshot
from hypothesis import given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.lib.manifest_generator import generate_manifest, rebuild_manifest
from clet.lib.markup import encode_href
from clet.lib.opf_project import OPF_NS, load_project, natural_key

if TYPE_CHECKING:
    from clet.lib.xml_io import Element

_MEDIA = {
    ".gif": "image/gif",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".ogg": "audio/ogg; codecs=opus",
    ".css": "text/css",
    ".ttf": "application/font-sfnt",
    ".otf": "application/vnd.ms-opentype",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}
_ORDER = ("cover-image", "glossary", "mathml", "svg", "nav", "search-key-map")
_PLAIN_SUFFIXES = (*_MEDIA, ".txt", ".XHTML", ".JPG", ".html")  # the last four get no item
_XHTML_NS = "http://www.w3.org/1999/xhtml"
_MATHML_NS = "http://www.w3.org/1998/Math/MathML"
_EPUB_NS = "http://www.idpf.org/2007/ops"


@dataclass(frozen=True)
class _File:
    """A generated content file and the manifest entry it must give."""

    name: str
    content: str
    media_type: str | None
    properties: frozenset[str]


@st.composite
def _file(draw: st.DrawFn, stem: str) -> _File:
    """Draw one content file named ``stem`` plus a suffix, with its expected media type and properties."""
    kind = draw(st.sampled_from(["plain", "xml-key-map", "xml-other", "xhtml"]))
    if kind == "plain":
        suffix = draw(st.sampled_from(_PLAIN_SUFFIXES))
        return _File(stem + suffix, "x", _MEDIA.get(suffix), frozenset())
    if kind == "xml-key-map":
        return _File(
            f"{stem}.xml",
            "<search-key-map/>",
            "application/vnd.epub.search-key-map+xml",
            frozenset({"glossary", "search-key-map"}),
        )
    if kind == "xml-other":
        root = draw(st.sampled_from(["root", "book"]))
        return _File(f"{stem}.xml", f"<{root}/>", None, frozenset())
    glossary, nav, glossary_nav, math, svg, svg_other = (draw(st.booleans()) for _ in range(6))
    body = ""
    properties: set[str] = set()
    if glossary:
        body += '<section epub:type="frontmatter glossary"><p>g</p></section>'
        properties.add("glossary")
    if nav:
        body += '<nav epub:type="toc"><ol/></nav>'
        properties.add("nav")
    if glossary_nav:  # a glossary token with a nav ancestor-or-self is not a glossary
        body += '<nav epub:type="landmarks glossary"><ol/></nav>'
    if svg:
        body += '<img src="a/b.svg" alt=""/>'
        properties.add("svg")
    if svg_other:
        body += '<img src="a.svg.png" alt=""/>'
    math_ns = f' xmlns:m="{_MATHML_NS}"' if math else ""
    if math:
        properties.add("mathml")
    content = f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"{math_ns}><body>{body}</body></html>'
    return _File(f"{stem}.xhtml", content, "application/xhtml+xml", frozenset(properties))


@st.composite
def _files(draw: st.DrawFn) -> list[_File]:
    """Draw files with unique stems, in unique directories-free names, one of which may be the cover."""
    count = draw(st.integers(0, 8))
    files = [draw(_file(f"f{index}")) for index in range(count)]
    if draw(st.booleans()):
        files.append(draw(_file("cover")))
    return files


# Feature: build-commands, Property 5: Manifest items and properties
# **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.6, 6.7, 6.8, 6.9, 6.10, 6.11**
@settings(max_examples=100, deadline=None)
@given(files=_files())
def test_manifest_items_and_properties(files: list[_File]) -> None:
    """One item per file with a media type, with exactly the expected properties in the documented order."""
    with tempfile.TemporaryDirectory() as tmp:
        root = make_project(Path(tmp), {f.name: f.content for f in files})
        manifest = generate_manifest(load_project(root))
    items = list(manifest)
    assert all(item.tag == f"{{{OPF_NS}}}item" for item in items)
    expected = {f.name: f for f in files if f.media_type is not None}
    assert sorted(str(item.get("id")) for item in items) == sorted(expected)
    for item in items:
        file = expected[str(item.get("id"))]
        assert item.get("media-type") == file.media_type
        wanted = set(file.properties)
        if Path(file.name).stem == "cover":
            wanted.add("cover-image")
        assert item.get("properties") == (" ".join(p for p in _ORDER if p in wanted) or None)


_SEGMENT = st.text(alphabet="abAB09 éè-_%", min_size=1, max_size=6)


@st.composite
def _paths(draw: st.DrawFn) -> list[str]:
    """Draw relative CSS paths (in a random creation order) with unique file names and some subdirectories."""
    count = draw(st.integers(0, 8))
    paths: list[str] = []
    for index in range(count):
        directories = draw(st.lists(_SEGMENT.filter(lambda s: s[0] != "."), max_size=2))
        name = f"{draw(st.integers(0, 12))}-{index}{draw(_SEGMENT)}.css"
        paths.append("/".join([*directories, name]))
    return draw(st.permutations(paths))


def _build(root: Path, paths: list[str], previous: str) -> tuple[bytes, list[tuple[str, str]]]:
    """Create a project with ``paths`` in the given order and a previous manifest; return the result."""
    make_project(root, dict.fromkeys(paths, "x"))
    opf = root / "src" / "epub" / "content.opf"
    opf.write_text(opf.read_text(encoding="utf-8").replace("<manifest/>", previous), encoding="utf-8")
    manifest = generate_manifest(load_project(root))
    return etree.tostring(manifest), [(str(i.get("href")), str(i.get("id"))) for i in manifest]


# Feature: build-commands, Property 6: Manifest href, id and ordering
# **Validates: Requirements 6.5, 6.12, 6.15**
@settings(max_examples=100, deadline=None)
@given(paths=_paths())
def test_manifest_href_id_and_ordering(paths: list[str]) -> None:
    """Items are in natural order of href, with encoded relative hrefs, name ids and no dependence on history."""
    previous = f'<manifest><item id="old" href="{"zz.css"}" media-type="text/css"/></manifest>'
    with tempfile.TemporaryDirectory() as tmp:
        first, pairs = _build(Path(tmp) / "a", paths, "<manifest/>")
        second, _pairs = _build(Path(tmp) / "b", paths[::-1], previous)
    assert first == second
    expected = sorted(
        ("/".join(encode_href(part) for part in path.split("/")), path.rsplit("/", 1)[-1]) for path in paths
    )
    assert sorted(pairs) == expected
    hrefs = [href for href, _id in pairs]
    assert hrefs == sorted(hrefs, key=natural_key)


_OTHER = {
    "spine": '<spine><itemref idref="a.css"/></spine>',
    "bindings": '<bindings><mediaType media-type="x" handler="y"/></bindings>',
    "collection": '<collection id="c"><link href="x"/></collection>',
    "metadata": '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>T</dc:title></metadata>',
    "manifest": '<manifest><item id="old" href="old.css" media-type="text/css"/></manifest>',
}


@st.composite
def _package_children(draw: st.DrawFn) -> list[str]:
    """Draw the ordered child names of a ``package``: 0 to 3 manifests, at most one metadata, some others."""
    names = draw(st.lists(st.sampled_from(["manifest", "spine", "bindings", "collection"]), max_size=6))
    if draw(st.booleans()):
        names.insert(draw(st.integers(0, len(names))), "metadata")
    return names


def _shape(element: Element) -> tuple[object, ...]:
    """Reduce an element to its tag, attributes, stripped text and children, ignoring formatting whitespace."""
    return (
        element.tag,
        tuple(sorted(element.attrib.items())),
        (element.text or "").strip(),
        tuple(_shape(child) for child in element),
    )


# Feature: build-commands, Property 7: Manifest splice and idempotence
# **Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5**
@settings(max_examples=100, deadline=None)
@given(names=_package_children())
def test_manifest_splice_and_idempotence(names: list[str]) -> None:
    """Each manifest is replaced in place (or one is inserted), the rest is unchanged, a second run is a no-op."""
    head = '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
    with tempfile.TemporaryDirectory() as tmp:
        root = make_project(Path(tmp), {"a.css": "x", "b.png": "x"})
        opf = root / "src" / "epub" / "content.opf"
        opf.write_text(head + "".join(_OTHER[n] for n in names) + "</package>\n", encoding="utf-8")
        before = {k: v for k, v in snapshot(root).items() if not k.endswith("content.opf")}
        original = etree.fromstring(opf.read_bytes())
        generated = _shape(generate_manifest(load_project(root)))

        built = rebuild_manifest(load_project(root))
        assert built.output is not None
        assert built.output.path == opf
        opf.write_bytes(built.output.data)
        result = etree.fromstring(opf.read_bytes())
        assert {k: v for k, v in snapshot(root).items() if not k.endswith("content.opf")} == before

        expected = [generated if child.tag == f"{{{OPF_NS}}}manifest" else _shape(child) for child in original]
        if "manifest" not in names:
            expected.insert(names.index("metadata") + 1 if "metadata" in names else 0, generated)
        assert [_shape(child) for child in result] == expected

        written = opf.read_bytes()
        again = rebuild_manifest(load_project(root))
        assert again.output is None
        assert opf.read_bytes() == written
