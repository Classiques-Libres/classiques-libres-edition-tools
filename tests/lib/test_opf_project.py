# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Example tests for clet.lib.opf_project (project loading, content files, batch run, splicing)."""

from __future__ import annotations

import logging
import socket
from typing import TYPE_CHECKING

import pytest
from helpers import make, make_project, records
from lxml import etree

from clet.errors import BuildError, ReportedError
from clet.lib.batch import Output
from clet.lib.markup_writer import format_tree
from clet.lib.opf_project import (
    OPF_NS,
    Built,
    Project,
    content_files,
    load_project,
    plan_output,
    process_projects,
    read_tree,
    render_element,
    splice,
)

if TYPE_CHECKING:
    from pathlib import Path

    from clet.lib.xml_io import Element

_CONTAINER_HEAD = '<?xml version="1.0" encoding="utf-8"?>\n'
_CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"


def _container(rootfile: str) -> str:
    """Build a container file around a ``rootfiles`` content."""
    head = f'{_CONTAINER_HEAD}<container xmlns="{_CONTAINER_NS}" version="1.0">'
    return f"{head}<rootfiles>{rootfile}</rootfiles></container>"


def _meta_inf(root: Path) -> Path:
    """Create and return `src/META-INF` under `root`."""
    path = root / "src" / "META-INF"
    path.mkdir(parents=True)
    return path


def _package(*children: str) -> Element:
    """Build a ``package`` element holding the given child markup."""
    return etree.fromstring(f'<package xmlns="{OPF_NS}">{"".join(children)}</package>')


def _names(package: Element) -> list[str]:
    """Return the local names of the children of ``package``."""
    return [etree.QName(child).localname for child in package]


def _new(name: str) -> Element:
    """Build an empty OPF element."""
    return etree.Element(f"{{{OPF_NS}}}{name}")


def test_load_project_valid(tmp_path: Path) -> None:
    """A valid project exposes its package file, tree, bytes and content directory."""
    make_project(tmp_path, {})
    project = load_project(tmp_path)
    assert project.metadata_path == tmp_path / "src" / "epub" / "content.opf"
    assert project.content_dir == tmp_path / "src" / "epub"
    assert project.package.tag == f"{{{OPF_NS}}}package"
    assert project.raw == project.metadata_path.read_bytes()


def test_load_project_container_missing(tmp_path: Path) -> None:
    """A missing container file raises BuildError naming it."""
    with pytest.raises(BuildError, match=r"container\.xml"):
        load_project(tmp_path)


def test_load_project_container_malformed(tmp_path: Path) -> None:
    """A malformed container file raises BuildError naming it."""
    make(_meta_inf(tmp_path), "container.xml", "<container>")
    with pytest.raises(BuildError, match=r"container\.xml"):
        load_project(tmp_path)


@pytest.mark.parametrize("rootfiles", ["", '<rootfile full-path=""/>', '<rootfile full-path="  "/>', "<rootfile/>"])
def test_load_project_rootfile_missing_or_empty(tmp_path: Path, rootfiles: str) -> None:
    """No rootfile, or one without a usable full-path, raises BuildError naming the container."""
    make(_meta_inf(tmp_path), "container.xml", _container(rootfiles))
    with pytest.raises(BuildError, match=r"container\.xml"):
        load_project(tmp_path)


def test_load_project_full_path_escapes_src(tmp_path: Path) -> None:
    """A full-path leaving ``src`` is rejected even if the target exists."""
    make_project(tmp_path, {})
    make(tmp_path, "outside.opf", f'<package xmlns="{OPF_NS}"/>')
    make(tmp_path / "src" / "META-INF", "container.xml", _container('<rootfile full-path="../../outside.opf"/>'))
    with pytest.raises(BuildError, match=r"container\.xml"):
        load_project(tmp_path)


def test_load_project_package_missing(tmp_path: Path) -> None:
    """A missing package file raises BuildError naming it."""
    make_project(tmp_path, {})
    (tmp_path / "src" / "epub" / "content.opf").unlink()
    with pytest.raises(BuildError, match=r"content\.opf"):
        load_project(tmp_path)


def test_load_project_package_invalid_utf8(tmp_path: Path) -> None:
    """A package file that is not UTF-8 raises BuildError naming it."""
    make_project(tmp_path, {})
    make(tmp_path / "src" / "epub", "content.opf", b"\xff\xfe<package/>")
    with pytest.raises(BuildError, match=r"content\.opf"):
        load_project(tmp_path)


def test_load_project_package_malformed(tmp_path: Path) -> None:
    """A malformed package file raises BuildError naming it."""
    make_project(tmp_path, {})
    make(tmp_path / "src" / "epub", "content.opf", "<package")
    with pytest.raises(BuildError, match=r"content\.opf"):
        load_project(tmp_path)


@pytest.mark.parametrize("root", ["<package/>", '<html xmlns="http://www.idpf.org/2007/opf"/>'])
def test_load_project_wrong_root(tmp_path: Path, root: str) -> None:
    """A root that is not ``{OPF}package`` raises BuildError naming the file."""
    make_project(tmp_path, {})
    make(tmp_path / "src" / "epub", "content.opf", root)
    with pytest.raises(BuildError, match=r"content\.opf"):
        load_project(tmp_path)


def test_read_tree_error_names_the_file(tmp_path: Path) -> None:
    """Missing, non-UTF-8 and malformed files raise BuildError (not CleanError) naming the file."""
    bad = make(tmp_path, "bad.xml", b"\xff")
    broken = make(tmp_path, "broken.xml", "<a>")
    for path in (tmp_path / "none.xml", bad, broken):
        with pytest.raises(BuildError, match=path.name):
            read_tree(path)
    good = make(tmp_path, "good.xml", "<a/>")
    tree, raw = read_tree(good)
    assert tree.getroot().tag == "a"
    assert raw == b"<a/>"


def test_read_tree_external_dtd_without_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An external DTD is neither fetched nor read; the undeclared entity is an error."""

    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "socket", fail)
    path = make(tmp_path, "a.opf", '<!DOCTYPE package SYSTEM "http://example.invalid/x.dtd"><package>&foo;</package>')
    with pytest.raises(BuildError, match=r"a\.opf"):
        read_tree(path)


def test_content_files(tmp_path: Path) -> None:
    """Dot files, dot directories and the package file are left out; the rest is in relative POSIX path order."""
    make_project(
        tmp_path,
        {
            "text/b.xhtml": "",
            "text/a.xhtml": "",
            "text/sub/c.xhtml": "",
            "css/core.css": "",
            "z.txt": "",
            ".hidden": "",
            ".git/config": "",
            "text/.cache/x.xhtml": "",
            "text/.dot.xhtml": "",
        },
    )
    project = load_project(tmp_path)
    base = project.content_dir
    assert [p.relative_to(base).as_posix() for p in content_files(project)] == [
        "css/core.css",
        "text/a.xhtml",
        "text/b.xhtml",
        "text/sub/c.xhtml",
        "z.txt",
    ]


def _build(project: Project) -> Built:
    """Build that shows the project directory name."""
    return Built(project.directory.name, None)


def test_process_projects_missing_logged_before_any_read(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Every missing directory is logged, then ReportedError is raised before any project is read."""
    ok = make_project(tmp_path / "ok", {})
    built: list[Project] = []
    gone = [tmp_path / "gone1", tmp_path / "gone2"]
    with pytest.raises(ReportedError):
        process_projects([ok, gone[0], gone[1]], lambda p: built.append(p) or _build(p), debug="d {path}")
    errors = records(caplog, logging.ERROR)
    assert len(errors) == 2
    assert str(gone[0]) in errors[0]
    assert str(gone[1]) in errors[1]
    assert not built


def test_process_projects_duplicates_and_order(tmp_path: Path) -> None:
    """Duplicates (by resolved path) run once; the order of the first occurrences is kept."""
    b, a = make_project(tmp_path / "b", {}), make_project(tmp_path / "a", {})
    results = process_projects([b, a, tmp_path / "b" / ".." / "b", b], _build, debug="d {path}")
    assert [r.shown for r in results] == ["b", "a"]


def test_process_projects_debug_lines(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """One debug line per processed directory, in order, and none for a duplicate."""
    caplog.set_level(logging.DEBUG)
    a, b = make_project(tmp_path / "a", {}), make_project(tmp_path / "b", {})
    process_projects([a, b, a], _build, debug="dir {path}")
    assert records(caplog, logging.DEBUG) == [f"dir {a}", f"dir {b}"]


def test_process_projects_first_error_stops(tmp_path: Path) -> None:
    """The first directory that fails to load raises BuildError and the later ones are not built."""
    a = make_project(tmp_path / "a", {})
    bad = tmp_path / "bad"
    bad.mkdir()
    c = make_project(tmp_path / "c", {})
    built: list[str] = []

    def build(project: Project) -> Built:
        built.append(project.directory.name)
        return _build(project)

    with pytest.raises(BuildError, match=r"container\.xml"):
        process_projects([a, bad, c], build, debug="d {path}")
    assert built == ["a"]


def test_plan_output(tmp_path: Path) -> None:
    """Bytes equal to the formatted tree give None; other bytes give an Output keeping the old bytes."""
    path = make(tmp_path, "a.opf", f'<package xmlns="{OPF_NS}"><manifest/></package>')
    tree, raw = read_tree(path)
    formatted = format_tree(tree, path=path).encode("utf-8")
    assert plan_output(path, tree, formatted) is None
    assert plan_output(path, tree, raw) == Output(path, formatted, raw)


def test_splice_replaces_existing(tmp_path: Path) -> None:
    """An existing element is replaced in place, keeping its tail; make receives the old element."""
    package = _package("<metadata/>", '<manifest id="old"/>', "<spine/>")
    seen: list[Element | None] = []

    def make_new(old: Element | None) -> Element:
        seen.append(old)
        return _new("manifest")

    splice(package, "manifest", make_new, after=("metadata",), at_end=True)
    assert _names(package) == ["metadata", "manifest", "spine"]
    assert package[1].get("id") is None
    assert len(seen) == 1
    assert seen[0] is not None


def test_splice_replaces_every_element() -> None:
    """Each of several elements with the name is replaced; none is added."""
    package = _package("<spine/>", "<manifest/>", "<spine/>")
    splice(package, "spine", lambda _old: _new("spine"), after=(), at_end=True)
    assert _names(package) == ["spine", "manifest", "spine"]
    assert all(child.get("id") is None for child in package)


def test_splice_inserts_after_first_anchor_found() -> None:
    """The first anchor name that has a child wins."""
    package = _package("<metadata/>", "<manifest/>", "<guide/>")
    splice(package, "spine", lambda _old: _new("spine"), after=("manifest", "metadata"), at_end=True)
    assert _names(package) == ["metadata", "manifest", "spine", "guide"]
    package = _package("<metadata/>", "<guide/>")
    splice(package, "spine", lambda _old: _new("spine"), after=("manifest", "metadata"), at_end=True)
    assert _names(package) == ["metadata", "spine", "guide"]


@pytest.mark.parametrize(("at_end", "expected"), [(True, ["guide", "spine"]), (False, ["spine", "guide"])])
def test_splice_without_anchor(at_end: bool, expected: list[str]) -> None:
    """With no anchor, the element goes to the end or to the start."""
    package = _package("<guide/>")
    splice(package, "spine", lambda _old: _new("spine"), after=("metadata",), at_end=at_end)
    assert _names(package) == expected


def test_render_element_without_declaration() -> None:
    """The element is formatted without the XML declaration and ends with exactly one LF."""
    element = etree.fromstring(f'<manifest xmlns="{OPF_NS}"><item id="a" href="a.xhtml"/></manifest>')
    text = render_element(element)
    assert text.startswith("<manifest")
    assert "<?xml" not in text
    assert text.endswith("</manifest>\n")
    assert not text.endswith("\n\n")
    assert 'href="a.xhtml"' in text
