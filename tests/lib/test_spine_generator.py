# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Example tests for clet.lib.spine_generator (grouping, ordering, hierarchy, splice)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from helpers import make, make_project

from clet.errors import BuildError
from clet.lib.opf_project import OPF_NS, load_project
from clet.lib.spine_generator import generate_spine, rebuild_spine

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_OPF_HEAD = '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
_METADATA = '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:language>fr</dc:language></metadata>'


def _page(body: str = "", *, matter: str | None = None) -> str:
    """Return an XHTML document whose ``body`` has the optional ``matter`` token and the given content."""
    attribute = f' epub:type="{matter}"' if matter else ""
    return (
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
        f"<body{attribute}>{body}</body></html>"
    )


def _kind(kind: str, matter: str | None = None) -> str:
    """Return a page holding one section of the given kind."""
    return _page(f'<section epub:type="{kind}"/>', matter=matter)


def _idrefs(root: Path, files: Mapping[str, str | bytes]) -> list[str]:
    """Generate the spine of a project made of ``files`` and return the ``idref`` of each ``itemref``."""
    spine = generate_spine(load_project(make_project(root, dict(files))))
    assert spine.tag == f"{{{OPF_NS}}}spine"
    assert all(item.get("linear") is None and list(item.attrib) == ["idref"] for item in spine)
    return [str(item.get("idref")) for item in spine]


def _rebuilt(root: Path, opf_body: str) -> str:
    """Write a package file with ``opf_body``, rebuild its spine and return the new package file text."""
    make_project(root, {"a.xhtml": _page()})
    make(root / "src" / "epub", "content.opf", f"{_OPF_HEAD}{opf_body}</package>\n")
    built = rebuild_spine(load_project(root))
    assert built.output is not None
    return built.output.data.decode("utf-8")


def test_french_book_full_order(tmp_path: Path) -> None:
    """Req 8.3 to 8.8: front, prologue first in body, natural chapter order, back kinds, fixed last files."""
    files = {
        "text/copyright-page.xhtml": _kind("copyright-page", "backmatter"),
        "text/colophon.xhtml": _kind("colophon", "backmatter"),
        "text/imprint.xhtml": _kind("imprint", "backmatter"),
        "text/notes.xhtml": _page(matter="backmatter"),
        "text/loi.xhtml": _kind("loi", "backmatter"),
        "text/appendix.xhtml": _kind("appendix", "backmatter"),
        "text/chapter-10.xhtml": _page("<section/>"),
        "text/chapter-2.xhtml": _page("<section/>"),
        "text/chapter-1.xhtml": _page("<section/>"),
        "text/prologue.xhtml": _kind("prologue"),
        "text/halftitlepage.xhtml": _kind("halftitlepage", "frontmatter"),
        "text/dedication.xhtml": _kind("dedication", "frontmatter"),
        "text/titlepage.xhtml": _kind("titlepage", "frontmatter"),
    }
    assert _idrefs(tmp_path, files) == [
        "titlepage.xhtml",
        "dedication.xhtml",
        "halftitlepage.xhtml",
        "prologue.xhtml",
        "chapter-1.xhtml",
        "chapter-2.xhtml",
        "chapter-10.xhtml",
        "appendix.xhtml",
        "loi.xhtml",
        "notes.xhtml",
        "imprint.xhtml",
        "colophon.xhtml",
        "copyright-page.xhtml",
    ]


def test_toc_nav_and_non_xhtml_files_excluded(tmp_path: Path) -> None:
    """Req 8.1: a ``nav`` with the ``toc`` token excludes the file; other kinds and non-XHTML files differ."""
    files = {
        "toc.xhtml": _page('<nav epub:type="toc"/>'),
        "landmarks.xhtml": _page('<nav epub:type="landmarks"/>'),
        "style.css": "",
        "a.txt": "x",
    }
    assert _idrefs(tmp_path, files) == ["landmarks.xhtml"]


def test_front_matter_kinds_before_other_front_files(tmp_path: Path) -> None:
    """Req 8.4: kinds in the fixed order, other front files by name, ``halftitlepage`` last."""
    files = {
        "z-other.xhtml": _page(matter="frontmatter"),
        "a-other.xhtml": _page(matter="frontmatter"),
        "half.xhtml": _kind("halftitlepage", "frontmatter"),
        "preface.xhtml": _kind("preface", "frontmatter"),
        "epigraph.xhtml": _kind("epigraph", "frontmatter"),
        "intro.xhtml": _kind("introduction", "frontmatter"),
    }
    assert _idrefs(tmp_path, files) == [
        "intro.xhtml",
        "preface.xhtml",
        "epigraph.xhtml",
        "a-other.xhtml",
        "z-other.xhtml",
        "half.xhtml",
    ]


def test_section_kind_found_at_any_depth_and_in_article(tmp_path: Path) -> None:
    """Req 8.3: the kind may sit on a nested section or on an article; a file is placed once."""
    files = {
        "b.xhtml": _page(
            '<div><article epub:type="dedication"><section epub:type="epigraph"/></article></div>', matter="frontmatter"
        ),
        "a.xhtml": _page(matter="frontmatter"),
    }
    assert _idrefs(tmp_path, files) == ["b.xhtml", "a.xhtml"]


def test_front_wins_over_back_when_both_tokens(tmp_path: Path) -> None:
    """Req 8.2: ``frontmatter`` is checked before ``backmatter`` among the children of the root."""
    page = (
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
        '<head epub:type="backmatter"/><body epub:type="frontmatter"/></html>'
    )
    files = {"a.xhtml": page, "b.xhtml": _page(), "c.xhtml": _page(matter="backmatter")}
    assert _idrefs(tmp_path, files) == ["a.xhtml", "b.xhtml", "c.xhtml"]


def test_duplicate_names_rejected(tmp_path: Path) -> None:
    """Req 8.9: two considered files with the same name raise a ``BuildError`` naming both."""
    project = load_project(make_project(tmp_path, {"text/a.xhtml": _page(), "other/a.xhtml": _page()}))
    with pytest.raises(BuildError) as error:
        generate_spine(project)
    assert "text" in str(error.value)
    assert "other" in str(error.value)


def test_same_name_in_excluded_file_is_not_a_duplicate(tmp_path: Path) -> None:
    """Req 8.9: a file that is not considered (toc, non-XHTML) cannot collide."""
    files = {"x/a.xhtml": _page('<nav epub:type="toc"/>'), "y/a.xhtml": _page()}
    assert _idrefs(tmp_path, files) == ["a.xhtml"]


def test_data_parent_places_child_after_parent(tmp_path: Path) -> None:
    """Req 9.1, 9.2: a child whose chain is ``p/z`` sorts right after its parent ``p``, before ``q``."""
    files = {
        "p.xhtml": _page('<section id="p"/>'),
        "q.xhtml": _page('<section id="q"/>'),
        "z.xhtml": _page('<section id="z" data-parent="p"/>'),
    }
    assert _idrefs(tmp_path, files) == ["p.xhtml", "z.xhtml", "q.xhtml"]


def test_data_parent_chain_of_three(tmp_path: Path) -> None:
    """Req 9.1: the Sort_Key lists the ids from the root-most ancestor down to the file's own id."""
    files = {
        "p.xhtml": _page('<section id="p"/>'),
        "q.xhtml": _page('<section id="q"/>'),
        "y.xhtml": _page('<section id="y" data-parent="x"/>'),
        "x.xhtml": _page('<section id="x" data-parent="p"/>'),
    }
    assert _idrefs(tmp_path, files) == ["p.xhtml", "x.xhtml", "y.xhtml", "q.xhtml"]


def test_data_parent_needs_id_and_parent_on_first_child(tmp_path: Path) -> None:
    """Req 9.1: only the first ``body`` child counts, and it needs both attributes; otherwise the file name."""
    files = {
        "b.xhtml": _page('<section data-parent="a"/>'),
        "a.xhtml": _page('<section id="a"/>'),
        "c.xhtml": _page('<p/><section id="c" data-parent="a"/>'),
    }
    assert _idrefs(tmp_path, files) == ["a.xhtml", "b.xhtml", "c.xhtml"]


def test_unmatched_data_parent_ends_chain(tmp_path: Path) -> None:
    """Req 9.4: an unknown parent id is the start of the chain (``missing/c`` sorts before ``n.xhtml``)."""
    files = {
        "n.xhtml": _page('<section id="n"/>'),
        "z.xhtml": _page('<section id="c" data-parent="missing"/>'),
    }
    assert _idrefs(tmp_path, files) == ["z.xhtml", "n.xhtml"]


def test_data_parent_cycle_rejected(tmp_path: Path) -> None:
    """Req 9.3: a chain that returns to an id already on it raises a ``BuildError`` naming file and id."""
    files: dict[str, str | bytes] = {
        "a.xhtml": _page('<section id="x1" data-parent="y1"/>'),
        "b.xhtml": _page('<section id="y1" data-parent="x1"/>'),
    }
    project = load_project(make_project(tmp_path, files))
    with pytest.raises(BuildError) as error:
        generate_spine(project)
    assert ".xhtml" in str(error.value)
    assert "x1" in str(error.value) or "y1" in str(error.value)


def test_self_parent_rejected(tmp_path: Path) -> None:
    """Req 9.3: a file that is its own parent is a cycle."""
    project = load_project(make_project(tmp_path, {"a.xhtml": _page('<section id="s" data-parent="s"/>')}))
    with pytest.raises(BuildError):
        generate_spine(project)


def test_rebuild_replaces_every_spine_keeping_attributes(tmp_path: Path) -> None:
    """Req 9.5: each ``spine`` is replaced in place, with its attributes and the extra ``itemref`` attributes."""
    old = (
        '<spine id="s" page-progression-direction="rtl">'
        '<itemref idref="a.xhtml" linear="no" id="r1"/><itemref idref="gone.xhtml" linear="no"/></spine>'
    )
    text = _rebuilt(tmp_path, f"{old}{_METADATA}<spine/>")
    assert text.count("<spine") == 2
    assert text.index("<spine") < text.index("<metadata")
    assert 'page-progression-direction="rtl"' in text
    assert 'id="s"' in text
    assert 'linear="no"' in text
    assert 'id="r1"' in text
    assert "gone.xhtml" not in text
    assert text.count('idref="a.xhtml"') == 2


def test_rebuild_idref_attribute_not_overwritten(tmp_path: Path) -> None:
    """Req 9.5: the ``idref`` of the new ``itemref`` is never taken from the old one."""
    text = _rebuilt(tmp_path, '<spine><itemref idref="a.xhtml"/></spine>')
    assert text.count("idref=") == 1


def test_rebuild_inserts_after_manifest(tmp_path: Path) -> None:
    """Req 9.6: no ``spine``, a ``manifest``: the spine follows it, even when ``metadata`` comes later."""
    text = _rebuilt(tmp_path, f"<manifest/>{_METADATA}<guide/>")
    assert text.index("<manifest") < text.index("<spine") < text.index("<metadata")


def test_rebuild_inserts_after_metadata_without_manifest(tmp_path: Path) -> None:
    """Req 9.6: no ``spine`` and no ``manifest``: the spine follows ``metadata``."""
    text = _rebuilt(tmp_path, f"{_METADATA}<guide/>")
    assert text.index("</metadata>") < text.index("<spine") < text.index("<guide")


def test_rebuild_appends_last_without_manifest_or_metadata(tmp_path: Path) -> None:
    """Req 9.6: no ``spine``, ``manifest`` or ``metadata``: the spine is the last child of ``package``."""
    text = _rebuilt(tmp_path, "<guide/>")
    assert text.index("<guide") < text.index("<spine")


def test_rebuild_shows_spine_and_is_idempotent(tmp_path: Path) -> None:
    """Req 9.7, 9.8: the shown text is the bare spine; a second run on the written file plans no write."""
    root = make_project(tmp_path, {"a.xhtml": _page()})
    built = rebuild_spine(load_project(root))
    assert built.shown.startswith("<spine")
    assert built.shown.endswith("</spine>\n")
    assert "<?xml" not in built.shown
    assert built.output is not None
    built.output.path.write_bytes(built.output.data)
    assert rebuild_spine(load_project(root)).output is None
