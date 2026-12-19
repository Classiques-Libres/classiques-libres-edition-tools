# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the draft builder: skeleton, force, atomicity, byte hygiene and import."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.errors import CletError, ImporterError
from clet.lib import draft_builder
from clet.lib.draft_builder import build_draft
from clet.lib.draft_request import DraftRequest
from clet.lib.importers import http_client

if TYPE_CHECKING:
    from collections.abc import Callable

_DC = "{http://purl.org/dc/elements/1.1/}"
_NAMES = st.from_regex(r"[A-Za-z][A-Za-z0-9 &]{0,15}", fullmatch=True).filter(lambda s: s.strip() == s)


def _request(
    out: Path,
    *,
    force: bool = False,
    author: list[str] | None = None,
    title: str | None = "Les Misérables",
    source_url: str | None = None,
    translator: str | None = None,
    illustrator: str | None = None,
) -> DraftRequest:
    return DraftRequest.from_options(
        author=["Victor Hugo"] if author is None else author,
        title=title,
        language="fr",
        translator=translator,
        illustrator=illustrator,
        email=None,
        source_url=source_url,
        license_=None,
        output_dir=out,
        force=force,
    )


def _no_fetch(url: str) -> bytes:
    raise AssertionError(url)


def _files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file())


def _check_skeleton(project: Path) -> None:
    assert sorted(p.name for p in (project / "src").iterdir()) == ["META-INF", "epub"]
    assert sorted(p.name for p in (project / "src/epub").iterdir() if p.is_dir()) == ["css", "images", "text"]
    assert [p.name for p in (project / "src/epub/css").iterdir()] == ["core.css"]
    assert (project / "mimetype").read_bytes() == b"application/epub+zip"
    container = etree.parse(project / "src/META-INF/container.xml")
    rootfiles = [e for e in container.iter() if isinstance(e.tag, str) and e.tag.endswith("rootfile")]
    assert len(rootfiles) == 1
    assert rootfiles[0].get("full-path") == "epub/content.opf"
    assert rootfiles[0].get("media-type") == "application/oebps-package+xml"


@settings(max_examples=25, deadline=None)
@given(author=_NAMES, title=_NAMES)
def test_skeleton_and_bytes(author: str, title: str) -> None:
    """Skeleton is exact for any names, and no file has a BOM or CR."""
    from clet.lib.slug import author_slug, slugify

    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        project = build_draft(_request(out, author=[author], title=title))
        assert project.name == f"{author_slug((author,))}_{slugify(title)}"
        assert [p.name for p in out.iterdir()] == [project.name]
        _check_skeleton(project)
        for f in _files(project):
            data = f.read_bytes()
            assert not data.startswith(b"\xef\xbb\xbf"), f
            assert b"\r" not in data, f


def test_build_draft_skeleton(tmp_path: Path) -> None:
    """A draft has the skeleton, exact mimetype and no leftover temp dir."""
    project = build_draft(_request(tmp_path))
    assert project == tmp_path / "victor-hugo_les-miserables"
    _check_skeleton(project)
    assert (project / "src/epub/text/body.xhtml").is_file()
    assert (project / "src/epub/images/logo.svg").is_file()
    assert [p.name for p in tmp_path.iterdir()] == [project.name]


def test_optional_people_in_files(tmp_path: Path) -> None:
    """Translator and illustrator reach the written colophon (Property 8, end to end)."""
    project = build_draft(_request(tmp_path, translator="Jane Roe", illustrator="John Doe"))
    colophon = (project / "src/epub/text/colophon.xhtml").read_text(encoding="utf-8")
    assert "Jane Roe" in colophon
    assert "John Doe" in colophon
    (tmp_path / "x").mkdir()
    plain = build_draft(_request(tmp_path / "x"))
    assert "Jane Roe" not in (plain / "src/epub/text/colophon.xhtml").read_text(encoding="utf-8")


def test_ampersand_title_parses(tmp_path: Path) -> None:
    """A title with & gives well-formed files (Requirement 3.5)."""
    project = build_draft(_request(tmp_path, title="Guerre & Paix", author=["A & B"]))
    for f in _files(project):
        if f.suffix in {".xhtml", ".opf", ".xml", ".svg"}:
            etree.parse(f)
    opf = etree.parse(project / "src/epub/content.opf")
    title_elem = opf.find(f".//{_DC}title")
    assert title_elem is not None
    assert title_elem.text == "Guerre & Paix"


# Feature: create-draft-command, Property 9: Existing directory untouched without force
def test_existing_needs_force(tmp_path: Path) -> None:
    """An existing project is kept without force and replaced with it (Requirement 1.7)."""
    project = build_draft(_request(tmp_path))
    (project / "old.txt").write_text("x", encoding="utf-8")
    before = {p: p.read_bytes() for p in _files(project)}
    with pytest.raises(CletError, match="already exists"):
        build_draft(_request(tmp_path))
    assert {p: p.read_bytes() for p in _files(project)} == before
    assert [p.name for p in tmp_path.iterdir()] == [project.name]


# Feature: create-draft-command, Property 10: Force replaces
def test_force_replaces(tmp_path: Path) -> None:
    """With force nothing of the old project remains (Requirement 1.8)."""
    project = build_draft(_request(tmp_path))
    (project / "old.txt").write_text("x", encoding="utf-8")
    (project / "src/epub/text/extra.xhtml").write_text("x", encoding="utf-8")
    build_draft(_request(tmp_path, force=True))
    assert not (project / "old.txt").exists()
    assert not (project / "src/epub/text/extra.xhtml").exists()
    _check_skeleton(project)
    assert [p.name for p in tmp_path.iterdir()] == [project.name]


# Feature: create-draft-command, Property 11: Failure leaves nothing
def _boom(*_a: object, **_k: object) -> None:
    raise OSError(5, "injected")


@pytest.mark.parametrize("target", ["_write_tree", "write_xml", "load_strings", "_move_into_place"])
@pytest.mark.parametrize("force", [False, True])
def test_failure_leaves_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str, force: bool) -> None:
    """A fault at any build step leaves no ``.clet-*`` and the old project intact (Requirement 1.9)."""
    old = build_draft(_request(tmp_path)) if force else None
    if old:
        (old / "old.txt").write_text("x", encoding="utf-8")
    before = sorted(p.name for p in tmp_path.iterdir())
    monkeypatch.setattr(draft_builder, target, _boom)
    with pytest.raises((OSError, CletError)):
        build_draft(_request(tmp_path, force=force))
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    if old:
        assert (old / "old.txt").read_text(encoding="utf-8") == "x"


def test_write_failure_is_clet_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """File write errors are reported as CletError and leave nothing."""
    monkeypatch.setattr(draft_builder, "write_xml", _boom)
    with pytest.raises(CletError):
        build_draft(_request(tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_import_failure_leaves_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A failing import touches nothing, even with force over an existing project."""
    project = build_draft(_request(tmp_path))
    (project / "old.txt").write_text("x", encoding="utf-8")

    def fetch(url: str) -> bytes:
        raise ImporterError(url, 500)

    req = _request(tmp_path, force=True, source_url="https://www.gutenberg.org/ebooks/7")
    monkeypatch.setattr(http_client, "fetch", fetch)
    with pytest.raises(ImporterError):
        build_draft(req)
    assert [p.name for p in tmp_path.iterdir()] == [project.name]
    assert (project / "old.txt").exists()


def test_failure_after_old_moved_aside_restores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """If the final rename fails after the old dir was set aside, the old dir is restored."""
    project = build_draft(_request(tmp_path))
    (project / "old.txt").write_text("x", encoding="utf-8")
    real_rename: Callable[[Path, Path], Path] = Path.rename

    def rename(self: Path, target: Path) -> Path:
        if self.name.startswith(".clet-") and not self.name.endswith(".old"):
            raise OSError(5, "injected")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(OSError, match="injected"):
        build_draft(_request(tmp_path, force=True))
    monkeypatch.undo()
    assert [p.name for p in tmp_path.iterdir()] == [project.name]
    assert (project / "old.txt").read_text(encoding="utf-8") == "x"


def test_missing_output_dir(tmp_path: Path) -> None:
    """A missing output directory is an error and is not created."""
    out = tmp_path / "nope"
    with pytest.raises(CletError):
        build_draft(_request(out))
    assert not out.exists()


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 1)() == 0, reason="root ignores permissions")
def test_read_only_output_dir(tmp_path: Path) -> None:
    """A read-only output directory is an error and stays empty."""
    out = tmp_path / "ro"
    out.mkdir()
    out.chmod(0o500)
    try:
        with pytest.raises(CletError):
            build_draft(_request(out))
        assert list(out.iterdir()) == []
    finally:
        out.chmod(0o700)


def test_no_source_never_fetches(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Without a source URL the HTTP client is never called."""
    monkeypatch.setattr(http_client, "fetch", _no_fetch)
    build_draft(_request(tmp_path))


def test_gutenberg_import_sets_source_and_metadata(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Gutenberg: author/title come from the source; dc:source is the normalized URL; body is imported."""
    start, end = "*** START OF THE PROJECT GUTENBERG EBOOK X ***", "*** END OF THE PROJECT GUTENBERG EBOOK X ***"
    page = (
        f"<html><body><pre>Title: Candide\nAuthor: Voltaire\n</pre><p>{start}</p><p>Bonjour</p><p>{end}</p>"
        "</body></html>"
    ).encode()
    req = _request(tmp_path, author=[], title=None, source_url="http://www.gutenberg.org/ebooks/42")
    monkeypatch.setattr(http_client, "fetch", lambda _u: page)  # pyright: ignore[reportUnknownArgumentType, reportUnknownLambdaType]
    project = build_draft(req)
    assert project.name == "voltaire_candide"
    opf = etree.parse(project / "src/epub/content.opf")
    source_elem = opf.find(f".//{_DC}source")
    assert source_elem is not None
    assert source_elem.text == "https://www.gutenberg.org/ebooks/42"
    assert "Bonjour" in (project / "src/epub/text/body.xhtml").read_text(encoding="utf-8")


def test_wikisource_import_sets_source(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Wikisource: dc:source is the normalized URL and the text lands in body.xhtml."""
    payload = json.dumps({"parse": {"text": "<p>Salut</p>"}}).encode()
    req = _request(tmp_path, source_url="http://fr.wikisource.org/wiki/Candide")
    monkeypatch.setattr(http_client, "fetch", lambda _u: payload)  # pyright: ignore[reportUnknownArgumentType, reportUnknownLambdaType]
    project = build_draft(req)
    opf = etree.parse(project / "src/epub/content.opf")
    source_elem = opf.find(f".//{_DC}source")
    assert source_elem is not None
    assert source_elem.text == "https://fr.wikisource.org/wiki/Candide"
    assert "Salut" in (project / "src/epub/text/body.xhtml").read_text(encoding="utf-8")
