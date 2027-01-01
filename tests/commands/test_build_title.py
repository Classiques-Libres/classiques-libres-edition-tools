# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``build-title``."""

import logging
import os
from pathlib import Path

import pytest
from helpers import assert_one_error, locale_table, make, records, run_fail, run_main, snapshot

from clet.commands import build_title
from clet.commands.clet_command import CMD_REGISTRY

NS = 'xmlns="http://www.w3.org/1999/xhtml"'


def doc(heading: str = "Chapitre", title: str | None = "Old") -> str:
    """Return an XHTML document whose first section holds ``heading`` as an ``h1``."""
    head = f"<head><title>{title}</title></head>" if title is not None else "<head/>"
    return f'<html {NS} xml:lang="fr">{head}<body><section><h1>{heading}</h1></section></body></html>'


def text(path: Path) -> str:
    """Return the text of a file."""
    return path.read_text(encoding="utf-8")


def test_registered_and_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The command is registered and ``-h`` lists its arguments."""
    assert CMD_REGISTRY["build-title"] is build_title.BuildTitle
    run_fail(monkeypatch, 0, ["build-title", "-h"])
    out = capsys.readouterr().out
    assert "TARGET" in out
    assert "--stdout" in out
    assert "--no-newline" in out


@pytest.mark.parametrize("argv", [[], ["--bogus", "x.xhtml"]])
def test_usage_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    """No Target and an unknown option are usage errors (exit 2); nothing is modified."""
    make(tmp_path, "a.xhtml", doc())
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 2, ["build-title", *argv])
    assert "usage" in capsys.readouterr().err.lower()
    assert snapshot(tmp_path) == before


def test_no_newline_without_stdout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``-n`` without ``-s`` is a usage error naming ``--no-newline``."""
    path = make(tmp_path, "a.xhtml", doc())
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 2, ["build-title", "-n", str(path)])
    assert "--no-newline" in capsys.readouterr().err
    assert snapshot(tmp_path) == before


def test_stdout_two_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``-s`` with more than one file is a usage error; nothing is modified or printed."""
    make(tmp_path, "a.xhtml", doc())
    make(tmp_path, "b.xhtml", doc())
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 2, ["build-title", "-s", str(tmp_path)])
    captured = capsys.readouterr()
    assert "usage" in captured.err.lower()
    assert captured.out == ""
    assert snapshot(tmp_path) == before


def test_missing_targets(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Each missing Target is one error naming it; exit 1 and no file is modified."""
    good = make(tmp_path, "a.xhtml", doc())
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["build-title", str(good), str(tmp_path / "n1.xhtml"), str(tmp_path / "n2")])
    errors = records(caplog, logging.ERROR)
    assert len(errors) == 2
    assert "n1.xhtml" in errors[0]
    assert "n2" in errors[1]
    assert snapshot(tmp_path) == before


def test_unsupported_file_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unsupported file Target is skipped with one warning; the rest is processed."""
    note = make(tmp_path, "note.txt", "hello")
    good = make(tmp_path, "a.xhtml", doc())
    run_main(monkeypatch, ["build-title", str(note), str(good)])
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert "note.txt" in warnings[0]
    assert note.read_bytes() == b"hello"
    assert "<title>Chapitre</title>" in text(good)


def test_no_file_found(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An empty directory gives a warning and exit status 0."""
    run_main(monkeypatch, ["build-title", str(tmp_path)])
    assert records(caplog, logging.WARNING) == [locale_table()[build_title.__name__]["warning.no-files"]]
    assert not records(caplog, logging.ERROR)


def test_directory_walk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Directories are walked recursively; dot-directories and other suffixes are skipped silently."""
    (tmp_path / "sub").mkdir()
    (tmp_path / ".hid").mkdir()
    deep = make(tmp_path / "sub", "a.xhtml", doc())
    hidden = make(tmp_path / ".hid", "b.xhtml", doc())
    other = make(tmp_path, "c.css", "p{}")
    run_main(monkeypatch, ["build-title", str(tmp_path)])
    assert "<title>Chapitre</title>" in text(deep)
    assert text(hidden) == doc()
    assert other.read_bytes() == b"p{}"
    assert not records(caplog, logging.WARNING)


def test_file_processed_once_in_order(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A file reached through several Targets is processed once; files go in ascending path order; ``-v`` logs them."""
    caplog.set_level(logging.DEBUG)
    b, a = make(tmp_path, "b.xhtml", doc()), make(tmp_path, "a.xhtml", doc())
    run_main(monkeypatch, ["-v", "build-title", str(b), str(tmp_path), str(a)])
    lines = [m for m in records(caplog, logging.DEBUG) if ".xhtml" in m]
    assert len(lines) == 2
    assert "a.xhtml" in lines[0]
    assert "b.xhtml" in lines[1]


def test_no_debug_without_verbose(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Without ``-v`` no per-file debug line is logged."""
    caplog.set_level(logging.INFO)
    path = make(tmp_path, "a.xhtml", doc())
    run_main(monkeypatch, ["build-title", str(path)])
    assert not [m for m in records(caplog, logging.DEBUG) if "a.xhtml" in m]


@pytest.mark.parametrize(("flags", "expected"), [(["-s"], "Chapitre\n"), (["-s", "-n"], "Chapitre")])
def test_stdout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], flags: list[str], expected: str
) -> None:
    """``-s`` prints the title and a newline, ``-n`` omits the newline; the file is not modified."""
    path = make(tmp_path, "a.xhtml", doc())
    run_main(monkeypatch, ["build-title", *flags, str(path)])
    assert capsys.readouterr().out == expected
    assert text(path) == doc()


def test_stdout_empty_title(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """``-s`` with an empty title warns and prints an empty title (just the newline)."""
    path = make(tmp_path, "a.xhtml", f"<html {NS}><head><title>T</title></head><body><p>x</p></body></html>")
    run_main(monkeypatch, ["build-title", "-s", str(path)])
    # The console log handler also writes to stdout: the warning line comes first, then the empty title.
    assert capsys.readouterr().out.split("\n", 1)[1] == "\n"
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(path) in warnings[0]


def test_empty_title_warning(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An empty title warns, leaves the file unchanged and exits 0; other files are processed."""
    empty_content = f"<html {NS}><head><title>T</title></head><body><p>x</p></body></html>"
    empty = make(tmp_path, "a.xhtml", empty_content)
    good = make(tmp_path, "b.xhtml", doc())
    run_main(monkeypatch, ["build-title", str(tmp_path)])
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(empty) in warnings[0]
    assert text(empty) == empty_content
    assert "<title>Chapitre</title>" in text(good)


def test_missing_title_element_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A file without ``head/title`` warns, stays unchanged and exits 0."""
    path = make(tmp_path, "a.xhtml", doc(title=None))
    run_main(monkeypatch, ["build-title", str(path)])
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(path) in warnings[0]
    assert text(path) == doc(title=None)


@pytest.mark.parametrize(
    ("content", "cause"),
    [(b"<html><p></html>", ""), (b"<p>ab\xff</p>", "offset 5")],
    ids=["malformed", "invalid-utf8"],
)
def test_unreadable_file_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    content: bytes,
    cause: str,
) -> None:
    """A malformed or non-UTF-8 file is one error naming it; no file is written, even a good earlier one."""
    make(tmp_path, "a.xhtml", doc())
    bad = make(tmp_path, "b.xhtml", content)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["build-title", str(tmp_path)])
    assert_one_error(caplog, str(bad), cause)
    assert snapshot(tmp_path) == before


def test_write_failure_restores(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A failed write is one error naming the file; files already replaced are restored."""
    make(tmp_path, "a.xhtml", doc())
    b = make(tmp_path, "b.xhtml", doc())
    before = snapshot(tmp_path)
    original = Path.replace

    def replace(self: Path, target: Path) -> Path:
        if Path(target).name == "b.xhtml":
            raise OSError(5, "disk full")
        return original(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    run_fail(monkeypatch, 1, ["build-title", str(tmp_path)])
    assert_one_error(caplog, str(b), "disk full")
    monkeypatch.undo()
    assert snapshot(tmp_path) == before


def test_unchanged_file_untouched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A file whose title is already right keeps its bytes and mtime; ``info.no-change`` is logged."""
    caplog.set_level(logging.INFO)
    path = make(tmp_path, "a.xhtml", doc())
    run_main(monkeypatch, ["build-title", str(path)])  # formats the file once
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    before = path.read_bytes()
    caplog.clear()
    run_main(monkeypatch, ["build-title", str(path)])
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == 1_000_000_000
    assert records(caplog, logging.INFO) == [locale_table()[build_title.__name__]["info.no-change"]]


def test_idempotent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A second run on the first run's output changes nothing."""
    caplog.set_level(logging.INFO)
    make(tmp_path, "a.xhtml", doc("Un <i>titre</i>"))
    make(tmp_path, "b.xhtml", doc("Autre"))
    run_main(monkeypatch, ["build-title", str(tmp_path)])
    first = snapshot(tmp_path)
    assert "<title>Un titre</title>" in first["a.xhtml"].decode()
    assert len(records(caplog, logging.INFO)) == 2
    caplog.clear()
    run_main(monkeypatch, ["build-title", str(tmp_path)])
    assert snapshot(tmp_path) == first
    assert records(caplog, logging.INFO) == [locale_table()[build_title.__name__]["info.no-change"]]
