# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.files (discovery, strict reading, atomic replacement)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from clet.commands import split_file
from clet.errors import CleanError, SplitFileError
from clet.i18n import translator
from clet.lib import files
from clet.lib.files import discover, read_text, replace_file

_ = translator(None)


def _touch(path: Path, content: str = "x") -> Path:
    """Create a file and its parents.

    Args:
        path: The file to create.
        content: Its text.

    Returns:
        The path.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_discover_missing_target(tmp_path: Path) -> None:
    """Checks that a missing target is reported."""
    result = discover([tmp_path / "nope"])
    assert result.missing == [tmp_path / "nope"]
    assert result.files == []


def test_discover_skips_dotted_subdirectory(tmp_path: Path) -> None:
    """Checks that hidden subdirectories below a target directory are skipped."""
    kept = _touch(tmp_path / "a" / "one.xhtml")
    _touch(tmp_path / ".git" / "two.xhtml")
    _touch(tmp_path / "a" / ".cache" / "three.css")
    assert discover([tmp_path]).files == [kept.resolve()]


def test_discover_dotted_directory_target_is_processed(tmp_path: Path) -> None:
    """Checks that a hidden target directory is itself processed."""
    kept = _touch(tmp_path / ".hidden" / "one.css")
    _touch(tmp_path / ".hidden" / ".sub" / "two.css")
    assert discover([tmp_path / ".hidden"]).files == [kept.resolve()]


def test_discover_dotted_file_target_is_processed(tmp_path: Path) -> None:
    """Checks that a hidden supported file given as a target is processed."""
    target = _touch(tmp_path / ".one.xhtml")
    assert discover([target]).files == [target.resolve()]


def test_discover_unsupported_file(tmp_path: Path) -> None:
    """Checks that unsupported files are skipped with a warning."""
    target = _touch(tmp_path / "a.txt")
    _touch(tmp_path / "d" / "b.txt")
    assert discover([target]).skipped == [target]
    result = discover([tmp_path / "d"])
    assert result.files == result.skipped == []


def test_discover_suffix_case_insensitive(tmp_path: Path) -> None:
    """Checks that supported suffixes are matched case-insensitively."""
    upper = _touch(tmp_path / "A.XHTML")
    mixed = _touch(tmp_path / "d" / "b.Css")
    assert discover([upper, tmp_path / "d"]).files == sorted([upper.resolve(), mixed.resolve()])


def test_discover_deduplicates_overlap(tmp_path: Path) -> None:
    """Checks that a file reached through several targets is processed once."""
    target = _touch(tmp_path / "d" / "a.xhtml")
    result = discover([tmp_path, tmp_path / "d", target, tmp_path / "d" / ".." / "d" / "a.xhtml"])
    assert result.files == [target.resolve()]


def test_discover_order_independent(tmp_path: Path) -> None:
    """Checks that files are processed in sorted path order, whatever the order of the targets."""
    first = _touch(tmp_path / "b" / "z.css")
    second = _touch(tmp_path / "a" / "y.xml")
    forward = discover([first, second, tmp_path])
    backward = discover([tmp_path, second, first])
    assert forward.files == backward.files == sorted([first.resolve(), second.resolve()])


def test_discover_custom_suffixes_skip_css(tmp_path: Path) -> None:
    """Checks that `suffixes` limits directory walks and lists an excluded file Target as skipped."""
    xhtml = _touch(tmp_path / "d" / "a.xhtml")
    css = _touch(tmp_path / "d" / "b.css")
    only = frozenset({".xhtml"})
    assert discover([tmp_path / "d"], only).files == [xhtml.resolve()]
    result = discover([css], only)
    assert result.files == []
    assert result.skipped == [css]


def test_read_text_removes_single_bom(tmp_path: Path) -> None:
    """Checks that exactly one leading byte order mark is removed."""
    path = tmp_path / "a.css"
    path.write_bytes(b"\xef\xbb\xbfa{}")
    text, data = read_text(path)
    assert text == "a{}"
    assert data == b"\xef\xbb\xbfa{}"


def test_read_text_keeps_second_bom(tmp_path: Path) -> None:
    """Checks that a second leading byte order mark is kept."""
    path = tmp_path / "a.css"
    path.write_bytes(b"\xef\xbb\xbf\xef\xbb\xbfa")
    assert read_text(path)[0] == "\ufeffa"


def test_read_text_keeps_crlf(tmp_path: Path) -> None:
    """Checks that CR and LF characters are read exactly as stored."""
    path = tmp_path / "a.css"
    path.write_bytes(b"a\r\nb\rc\n")
    assert read_text(path)[0] == "a\r\nb\rc\n"


def test_read_text_invalid_utf8_names_offset(tmp_path: Path) -> None:
    """Checks that invalid UTF-8 is reported with the file and the offset of the first bad byte."""
    path = tmp_path / "a.css"
    path.write_bytes(b"abc\xff")
    with pytest.raises(CleanError) as info:
        read_text(path)
    assert str(path) in str(info.value)
    assert "3" in str(info.value)


def test_read_text_unreadable_names_cause(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that an unreadable file is reported with the file and the operating system cause."""
    path = _touch(tmp_path / "locked.css")

    def deny(self: Path) -> bytes:
        raise PermissionError(13, os.strerror(13))

    monkeypatch.setattr(Path, "read_bytes", deny)
    with pytest.raises(CleanError) as info:
        read_text(path)
    assert str(path) in str(info.value)
    assert os.strerror(13) in str(info.value)


@pytest.mark.parametrize(("name", "key"), [("gone.css", "error.file-missing"), ("", "error.not-a-file")])
def test_read_text_missing_or_not_a_file(tmp_path: Path, name: str, key: str) -> None:
    """Checks that a missing path and a directory are reported before reading."""
    path = tmp_path / name
    with pytest.raises(CleanError) as info:
        read_text(path)
    assert str(info.value) == _(key, ns=files.__name__).format(path=path)


@pytest.mark.parametrize("key", ["error.file-missing", "error.not-a-file", "error.invalid-utf8"])
def test_read_text_custom_error_and_messages(tmp_path: Path, key: str) -> None:
    """Checks that ``error`` and ``ns`` select the exception class and the split-file messages."""
    path = tmp_path / "a.html"
    if key == "error.not-a-file":
        path.mkdir()
    elif key == "error.invalid-utf8":
        path.write_bytes(b"caf\xe9")
    with pytest.raises(SplitFileError) as info:
        read_text(path, error=SplitFileError, ns=split_file.__name__)
    assert str(info.value) == _(key, ns=split_file.__name__).format(path=path)


@pytest.mark.skipif(sys.platform == "win32", reason="windows ignores permissions")
def test_replace_file_content_and_mode(tmp_path: Path) -> None:
    """Checks that a replaced file gets the new content and keeps its permission bits."""
    path = _touch(tmp_path / "a.css", "old")
    path.chmod(0o640)
    replace_file(path, "néw".encode())
    assert path.read_bytes() == "néw".encode()
    assert path.stat().st_mode & 0o777 == 0o640
    assert [p.name for p in tmp_path.iterdir()] == ["a.css"]


def test_replace_file_failure_leaves_target_and_no_temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that a failed write keeps the old content and leaves no temporary file."""
    path = _touch(tmp_path / "a.css", "old")

    def fail(self: Path, target: Path) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(CleanError) as info:
        replace_file(path, b"new")
    assert str(path) in str(info.value)
    assert "No space left on device" in str(info.value)
    assert path.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["a.css"]
