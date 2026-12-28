# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.chapter_writer."""

from __future__ import annotations

from pathlib import Path

import pytest

from clet.errors import SplitFileError
from clet.lib.chapter_writer import write_chapters

_REPLACE = Path.replace
_WRITE_BYTES = Path.write_bytes


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """Return an existing source file outside the output directory."""
    path = tmp_path / "source.html"
    path.write_text("source", encoding="utf-8")
    return path


def _leftovers(out: Path) -> list[Path]:
    """Return staging or backup directories left in ``out``."""
    return list(out.glob(".clet-*"))


def test_lf_utf8_no_bom(tmp_path: Path, source: Path) -> None:
    """CRLF content is written with LF, UTF-8 and no BOM."""
    out = tmp_path / "out"
    paths = write_chapters(out, [("a.xhtml", "é\r\nb\r\n")], source=source, force=False)
    assert paths == [out / "a.xhtml"]
    assert paths[0].read_bytes() == "é\nb\n".encode()
    assert _leftovers(out) == []


def test_nested_output_dir_created(tmp_path: Path, source: Path) -> None:
    """Missing parent directories are created."""
    out = tmp_path / "x" / "y"
    write_chapters(out, [("a.xhtml", "a")], source=source, force=False)
    assert (out / "a.xhtml").read_text(encoding="utf-8") == "a"


def test_output_path_is_file(tmp_path: Path, source: Path) -> None:
    """An output path that is a regular file is reported."""
    with pytest.raises(SplitFileError):
        write_chapters(source, [("a.xhtml", "a")], source=source, force=True)


def test_existing_without_force_names_first_and_changes_nothing(tmp_path: Path, source: Path) -> None:
    """Without force, the first existing target is named and nothing is written."""
    out = tmp_path / "out"
    out.mkdir()
    (out / "b.xhtml").write_text("old-b", encoding="utf-8")
    (out / "c.xhtml").write_text("old-c", encoding="utf-8")
    rendered = [("a.xhtml", "A"), ("b.xhtml", "B"), ("c.xhtml", "C")]
    with pytest.raises(SplitFileError) as exc:
        write_chapters(out, rendered, source=source, force=False)
    assert "b.xhtml" in str(exc.value)
    assert "c.xhtml" not in str(exc.value)
    assert sorted(p.name for p in out.iterdir()) == ["b.xhtml", "c.xhtml"]
    assert (out / "b.xhtml").read_text(encoding="utf-8") == "old-b"


def test_force_overwrites(tmp_path: Path, source: Path) -> None:
    """With force, existing targets are replaced."""
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.xhtml").write_text("old", encoding="utf-8")
    write_chapters(out, [("a.xhtml", "new")], source=source, force=True)
    assert (out / "a.xhtml").read_text(encoding="utf-8") == "new"
    assert _leftovers(out) == []


@pytest.mark.parametrize("force", [False, True])
def test_source_as_target_rejected(tmp_path: Path, force: bool) -> None:
    """The source file is never overwritten, with or without force."""
    src = tmp_path / "book.xhtml"
    src.write_text("original", encoding="utf-8")
    with pytest.raises(SplitFileError) as exc:
        write_chapters(tmp_path, [("book.xhtml", "new")], source=src, force=force)
    assert "book.xhtml" in str(exc.value)
    assert src.read_text(encoding="utf-8") == "original"


def test_stage_failure_leaves_output_unchanged(tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A failure while staging leaves the existing files and no staging directory."""
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.xhtml").write_text("old", encoding="utf-8")
    calls: list[int] = []

    def failing(self: Path, data: bytes) -> int:
        calls.append(1)
        if len(calls) == 2:
            raise OSError(28, "No space left on device", str(self))
        return _WRITE_BYTES(self, data)

    monkeypatch.setattr(Path, "write_bytes", failing)
    with pytest.raises(SplitFileError, match="No space left"):
        write_chapters(out, [("a.xhtml", "A"), ("b.xhtml", "B")], source=source, force=True)
    assert [p.name for p in out.iterdir()] == ["a.xhtml"]
    assert (out / "a.xhtml").read_text(encoding="utf-8") == "old"


def _fail_replace_into(monkeypatch: pytest.MonkeyPatch, *, fail_when: str, also_restore: bool = False) -> None:
    """Make ``Path.replace`` fail when moving a staged file onto ``fail_when``, and optionally restores."""

    def replace(self: Path, target: Path) -> Path:
        target_path = Path(target)
        if target_path.name == fail_when and self.parent.name != "backup":
            raise OSError(5, "Input/output error", str(target_path))
        if also_restore and self.parent.name == "backup":
            raise OSError(5, "Input/output error", str(target_path))
        return _REPLACE(self, target)

    monkeypatch.setattr(Path, "replace", replace)


def test_commit_failure_rolls_back(tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A commit failure removes new files, restores backups and leaves no .clet-* directory."""
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.xhtml").write_text("old-a", encoding="utf-8")
    _fail_replace_into(monkeypatch, fail_when="c.xhtml")
    rendered = [("a.xhtml", "A"), ("b.xhtml", "B"), ("c.xhtml", "C")]
    with pytest.raises(SplitFileError, match="Input/output error") as exc:
        write_chapters(out, rendered, source=source, force=True)
    assert "restored" not in str(exc.value)
    assert sorted(p.name for p in out.iterdir()) == ["a.xhtml"]
    assert (out / "a.xhtml").read_text(encoding="utf-8") == "old-a"


def test_unrestorable_backup_is_kept_and_named(tmp_path: Path, source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """When a backup cannot be restored, its directory is kept and named in the error."""
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.xhtml").write_text("old-a", encoding="utf-8")
    _fail_replace_into(monkeypatch, fail_when="b.xhtml", also_restore=True)
    with pytest.raises(SplitFileError) as exc:
        write_chapters(out, [("a.xhtml", "A"), ("b.xhtml", "B")], source=source, force=True)
    kept = _leftovers(out)
    assert len(kept) == 1
    assert str(kept[0]) in str(exc.value)
    assert str(out / "a.xhtml") in str(exc.value)
    assert [p.read_text(encoding="utf-8") for p in kept[0].iterdir()] == ["old-a"]
