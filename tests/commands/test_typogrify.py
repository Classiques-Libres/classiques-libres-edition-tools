# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``typogrify``."""

import logging
import os
import socket
import sys
from pathlib import Path
from typing import Any

import pytest

from clet import cli
from clet.commands import typogrify
from clet.commands.clet_command import CMD_REGISTRY

NS = 'xmlns="http://www.w3.org/1999/xhtml"'
DIRTY = f'<html {NS} xml:lang="fr"><body><p>Bonjour !</p></body></html>'
TYPOGRAPHED = f'<html {NS} xml:lang="fr"><body><p>Bonjour\u202f!</p></body></html>'
FORMATTED = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    f'<html {NS} xml:lang="fr">\n\t<body>\n\t\t<p>Bonjour\u202f!</p>\n\t</body>\n</html>\n'
)
MALFORMED = "<html><p></html>"


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str, global_flags: tuple[str, ...] = ()) -> None:
    """Run ``cli.main()`` for the ``typogrify`` sub-command with the given command-line arguments."""
    monkeypatch.setattr(sys, "argv", ["clet", *global_flags, "typogrify", *args])
    cli.main()


def run_fail(monkeypatch: pytest.MonkeyPatch, code: int, *args: str) -> None:
    """Run typogrify and assert it exits with ``code``."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, *args)
    assert e.value.code == code


def make(tmp_path: Path, name: str, content: str | bytes = DIRTY) -> Path:
    """Write a file into ``tmp_path`` without newline translation and return its path."""
    path = tmp_path / name
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def snapshot(tmp_path: Path) -> dict[str, bytes]:
    """Return the bytes of every file under ``tmp_path``."""
    return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*")) if p.is_file()}


def records(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    """Return the messages logged at exactly ``level``."""
    return [r.getMessage() for r in caplog.records if r.levelno == level]


def assert_one_error(caplog: pytest.LogCaptureFixture, *names: str) -> None:
    """Assert exactly one error record, naming every one of ``names``."""
    errors = records(caplog, logging.ERROR)
    assert len(errors) == 1
    for name in names:
        assert name in errors[0]


def body(path: Path) -> str:
    """Return the text of a file."""
    return path.read_text(encoding="utf-8")


def test_registered_and_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The command is registered and ``-h`` lists its arguments."""
    assert CMD_REGISTRY["typogrify"] is typogrify.Typogrify
    run_fail(monkeypatch, 0, "-h")
    out = capsys.readouterr().out
    assert "TARGET" in out or "targets" in out
    assert "--no-quotes" in out


def test_no_target(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """No Target is a usage error (exit 2) and nothing is modified."""
    make(tmp_path, "a.xhtml")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 2)
    assert "usage" in capsys.readouterr().err.lower()
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("missing", [["nope.xhtml"], ["nope1.xhtml", "nope2"]])
def test_missing_targets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture, missing: list[str]
) -> None:
    """Each missing Target is one error naming it; exit 1 and no file is modified."""
    make(tmp_path, "a.xhtml")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path / "a.xhtml"), *(str(tmp_path / m) for m in missing))
    errors = records(caplog, logging.ERROR)
    assert len(errors) == len(missing)
    for name, message in zip(missing, errors, strict=True):
        assert name in message
    assert snapshot(tmp_path) == before


def test_directory_walk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Directories are walked recursively; hidden subdirectories and other suffixes are skipped silently."""
    (tmp_path / "sub").mkdir()
    (tmp_path / ".hid").mkdir()
    deep = make(tmp_path / "sub", "a.xhtml")
    hidden = make(tmp_path / ".hid", "b.xhtml")
    other = make(tmp_path, "c.css", "p{}")
    run_main(monkeypatch, str(tmp_path))
    assert body(deep) == FORMATTED
    assert body(hidden) == DIRTY
    assert other.read_bytes() == b"p{}"
    assert not records(caplog, logging.WARNING)


def test_hidden_target_directory_processed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A Target directory whose own name starts with ``.`` is still processed."""
    (tmp_path / ".top").mkdir()
    path = make(tmp_path / ".top", "a.xhtml")
    run_main(monkeypatch, str(tmp_path / ".top"))
    assert body(path) == FORMATTED


def test_unsupported_file_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unsupported file Target is skipped with one warning; the rest is processed."""
    note = make(tmp_path, "note.txt", "hello")
    good = make(tmp_path, "a.xhtml")
    run_main(monkeypatch, str(note), str(good))
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert "note.txt" in warnings[0]
    assert note.read_bytes() == b"hello"
    assert body(good) == FORMATTED


def test_file_processed_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A file reached through several Targets is processed once, in sorted order."""
    caplog.set_level(logging.DEBUG)
    b, a = make(tmp_path, "b.xhtml"), make(tmp_path, "a.xhtml")
    run_main(monkeypatch, str(b), str(tmp_path), str(a), global_flags=("-v",))
    lines = records(caplog, logging.DEBUG)
    lines = [m for m in lines if ".xhtml" in m]
    assert len(lines) == 2
    assert "a.xhtml" in lines[0]
    assert "b.xhtml" in lines[1]


def test_no_file_found(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An empty directory gives a warning and exit status 0."""
    run_main(monkeypatch, str(tmp_path))
    assert records(caplog, logging.WARNING) == [typogrify._("warning.no-files")]  # pyright: ignore[reportPrivateUsage]
    assert not records(caplog, logging.ERROR)


def test_verbose_debug_lines(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """``-v`` gives one debug line per file in processing order; none without it."""
    caplog.set_level(logging.INFO)
    b, a = make(tmp_path, "b.xhtml", TYPOGRAPHED), make(tmp_path, "a.xhtml", TYPOGRAPHED)
    run_main(monkeypatch, str(b), str(a))
    assert not [m for m in records(caplog, logging.DEBUG) if "typogrifying" in m]
    caplog.clear()
    caplog.set_level(logging.DEBUG)
    run_main(monkeypatch, str(b), str(a), global_flags=("-v",))
    lines = [m for m in records(caplog, logging.DEBUG) if "typogrifying" in m]
    assert len(lines) == 2
    assert "a.xhtml" in lines[0]
    assert "b.xhtml" in lines[1]


def test_read_error_first_failure_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unreadable file and a later invalid one: only the first is reported; nothing changes."""
    a, b = make(tmp_path, "a.xhtml"), make(tmp_path, "b.xhtml", b"<p>\xff</p>")
    make(tmp_path, "c.xhtml")
    before = snapshot(tmp_path)
    original = Path.read_bytes

    def read_bytes(self: Path) -> bytes:
        if self.name == "a.xhtml":
            raise PermissionError(13, "Permission denied")
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    run_fail(monkeypatch, 1, str(tmp_path))
    assert_one_error(caplog, str(a), "Permission denied")
    assert str(b) not in caplog.text
    monkeypatch.undo()
    assert snapshot(tmp_path) == before


def test_invalid_utf8(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Invalid UTF-8 names the file; later files are not examined."""
    make(tmp_path, "a.xhtml")
    bad = make(tmp_path, "b.xhtml", b"<p>ab\xff</p>")
    make(tmp_path, "c.xhtml", b"\xfe")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path))
    assert_one_error(caplog, str(bad), "offset 5")
    assert snapshot(tmp_path) == before


def test_empty_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An empty file is an error naming it; nothing is written."""
    make(tmp_path, "a.xhtml")
    empty = make(tmp_path, "b.xhtml", b"")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path))
    assert_one_error(caplog, str(empty))
    assert snapshot(tmp_path) == before


def test_malformed_second_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A malformed second file leaves the first, which needs rewriting, untouched."""
    make(tmp_path, "a.xhtml")
    bad = make(tmp_path, "b.xhtml", MALFORMED)
    make(tmp_path, "c.xhtml", MALFORMED)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path))
    assert_one_error(caplog, str(bad))
    assert snapshot(tmp_path) == before


def test_external_dtd_no_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An external DTD is never fetched: no socket is created."""
    content = f'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://example.invalid/xhtml11.dtd">\n{DIRTY}'
    path = make(tmp_path, "a.xhtml", content)

    def fail(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", fail)
    run_main(monkeypatch, str(path))
    assert "\u202f!" in body(path)


def test_no_root_language(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A root without language is warned about and skipped; the next file is processed."""
    nolang = make(tmp_path, "a.xhtml", f"<html {NS}><body><p>Bonjour !</p></body></html>")
    blank = make(tmp_path, "b.xhtml", f'<html {NS} lang=" "><body><p>Bonjour !</p></body></html>')
    good = make(tmp_path, "c.xhtml")
    before = {p: p.read_bytes() for p in (nolang, blank)}
    run_main(monkeypatch, str(tmp_path))
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 2
    assert str(nolang) in warnings[0]
    assert str(blank) in warnings[1]
    assert {p: p.read_bytes() for p in (nolang, blank)} == before
    assert body(good) == FORMATTED


def test_language_conflict(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Conflicting ``xml:lang`` and ``lang`` warn once and ``xml:lang`` wins."""
    path = make(tmp_path, "a.xhtml", f'<html {NS} xml:lang="fr" lang="en"><body><p>Bonjour !</p></body></html>')
    run_main(monkeypatch, str(path))
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(path) in warnings[0]
    assert '"fr"' in warnings[0]
    assert '"en"' in warnings[0]
    assert "\u202f!" in body(path)
    assert not records(caplog, logging.ERROR)


def test_odd_quotes_warning(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An odd number of straight double quotes warns with the line; quotes stay; exit 0."""
    content = f'<html {NS} xml:lang="fr">\n<body>\n<p>Il dit "salut</p>\n</body>\n</html>'
    path = make(tmp_path, "a.xhtml", content)
    run_main(monkeypatch, str(path))
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(path) in warnings[0]
    assert "line 3" in warnings[0]
    assert path.read_bytes() == content.encode()


def test_no_quotes_flag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """``-n`` keeps straight quotes, logs no odd-quote warning and applies other rules."""
    text = f'<html {NS} xml:lang="fr"><body><p>"un" l\'ami "deux !</p></body></html>'
    quoted = make(tmp_path, "a.xhtml", text)
    run_main(monkeypatch, "-n", str(quoted))
    result = body(quoted)
    assert '"un"' in result
    assert "l'ami" in result
    assert "\u202f!" in result
    assert not records(caplog, logging.WARNING)
    other = make(tmp_path, "b.xhtml", f'<html {NS} xml:lang="fr"><body><p>"un" l\'ami</p></body></html>')
    run_main(monkeypatch, str(other))
    assert "«\u202fun\u202f»" in body(other)
    assert "l\u2019ami" in body(other)


def test_unchanged_keeps_mtime(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A file with nothing to change is not written: same bytes, same mtime."""
    caplog.set_level(logging.INFO)
    path = make(tmp_path, "a.xhtml", TYPOGRAPHED)
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    run_main(monkeypatch, str(path))
    assert path.read_bytes() == TYPOGRAPHED.encode()
    assert path.stat().st_mtime_ns == 1_000_000_000
    assert records(caplog, logging.INFO) == [typogrify._("info.no-change")]  # pyright: ignore[reportPrivateUsage]


def test_info_line_per_rewritten_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """One info line per rewritten file in order, none for the unchanged one."""
    caplog.set_level(logging.INFO)
    make(tmp_path, "a.xhtml")
    make(tmp_path, "b.xhtml", TYPOGRAPHED)
    make(tmp_path, "c.xhtml")
    run_main(monkeypatch, str(tmp_path))
    infos = records(caplog, logging.INFO)
    assert len(infos) == 2
    assert "a.xhtml" in infos[0]
    assert "c.xhtml" in infos[1]


def test_write_failure_second_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A failed replacement of the second file stops the run, keeps later files, leaves no temp file."""
    caplog.set_level(logging.INFO)
    a, b, c = (make(tmp_path, f"{n}.xhtml") for n in "abc")
    before = snapshot(tmp_path)
    original = Path.replace

    def replace(self: Path, target: Any) -> Path:
        if Path(target).name == "b.xhtml":
            raise OSError(5, "disk full")
        return original(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    run_fail(monkeypatch, 1, str(tmp_path))
    assert_one_error(caplog, str(b), "disk full")
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(a) in warnings[0]
    assert str(c) not in warnings[0]
    assert body(a) == FORMATTED
    after = snapshot(tmp_path)
    assert after["b.xhtml"] == before["b.xhtml"]
    assert after["c.xhtml"] == before["c.xhtml"]
    assert set(after) == {"a.xhtml", "b.xhtml", "c.xhtml"}
    assert not records(caplog, logging.INFO)


def test_write_failure_first_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """When the first write fails, the report says no file was rewritten."""
    make(tmp_path, "a.xhtml")
    before = snapshot(tmp_path)

    def replace(self: Path, target: Any) -> Path:
        raise OSError(5, "disk full")

    monkeypatch.setattr(Path, "replace", replace)
    run_fail(monkeypatch, 1, str(tmp_path))
    assert records(caplog, logging.WARNING) == [typogrify._("warning.none-rewritten")]  # pyright: ignore[reportPrivateUsage]
    assert snapshot(tmp_path) == before


def test_second_run_rewrites_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A second run on the same project rewrites no file."""
    (tmp_path / "text").mkdir()
    paths = [make(tmp_path / "text", "a.xhtml"), make(tmp_path / "text", "b.xhtml", DIRTY.replace("!", "?"))]
    run_main(monkeypatch, str(tmp_path))
    first = snapshot(tmp_path)
    for path in paths:
        os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    run_main(monkeypatch, str(tmp_path))
    assert snapshot(tmp_path) == first
    assert all(p.stat().st_mtime_ns == 1_000_000_000 for p in paths)
