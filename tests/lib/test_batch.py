# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.batch (discovery report, ordered replacement)."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest
from helpers import make, records

from clet.errors import BuildError, ReportedError
from clet.lib.batch import Output, discover_or_report, replace_all, replace_or_restore

XHTML = frozenset({".xhtml"})
MESSAGES = {"missing": "missing {path}", "no_files": "nothing"}


def test_discover_or_report_missing_raises(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Every missing target is logged as an error, then ReportedError is raised."""
    a, b = tmp_path / "a", tmp_path / "b"
    with pytest.raises(ReportedError):
        discover_or_report([a, b], XHTML, **MESSAGES)
    assert records(caplog, logging.ERROR) == [f"missing {a}", f"missing {b}"]


def test_discover_or_report_skipped_and_none(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A skipped target gives one warning; no file left gives the no-files warning and None."""
    note = make(tmp_path, "note.txt", "x")
    assert discover_or_report([note], XHTML, **MESSAGES) is None
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 2
    assert str(note) in warnings[0]
    assert warnings[1] == "nothing"


def test_discover_or_report_files(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Found files are returned sorted, without any log."""
    b, a = make(tmp_path, "b.xhtml", ""), make(tmp_path, "a.xhtml", "")
    assert discover_or_report([tmp_path], XHTML, **MESSAGES) == [a.resolve(), b.resolve()]
    assert not caplog.records


def test_replace_all_writes_in_order(tmp_path: Path) -> None:
    """Every file gets its new content; the written files are returned in order."""
    a, b = make(tmp_path, "a.xhtml", "old"), make(tmp_path, "b.xhtml", "old")
    assert replace_all([(b, b"B"), (a, b"A")]) == [b, a]
    assert (a.read_bytes(), b.read_bytes()) == (b"A", b"B")
    assert replace_all([]) == []


@pytest.mark.parametrize("fail_at", [0, 1])
def test_replace_all_failure_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, fail_at: int
) -> None:
    """A failed write logs the error and what was already rewritten, stops, and raises ReportedError."""
    paths = [make(tmp_path, f"{n}.xhtml", "old") for n in "abc"]
    real = Path.replace
    calls: list[int] = []

    def replace(self: Path, target: Path) -> Path:
        calls.append(1)
        if len(calls) > fail_at:
            raise OSError(28, "No space left on device")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    with pytest.raises(ReportedError):
        replace_all([(p, b"new") for p in paths])
    errors = records(caplog, logging.ERROR)
    assert len(errors) == 1
    assert str(paths[fail_at]) in errors[0]
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert (str(paths[0]) in warnings[0]) == (fail_at == 1)
    assert [p.read_bytes() for p in paths[fail_at:]] == [b"old"] * (3 - fail_at)


def _outputs(tmp_path: Path) -> list[Output]:
    """Three files holding ``old``, each planned to become ``new``."""
    return [Output(make(tmp_path, f"{n}.opf", "old"), b"new", b"old") for n in "abc"]


def _fail_replace(monkeypatch: pytest.MonkeyPatch, failing: set[int]) -> None:
    """Make the calls of ``Path.replace`` whose zero-based index is in ``failing`` raise ``OSError``."""
    real = Path.replace
    calls: list[int] = []

    def replace(self: Path, target: Path) -> Path:
        calls.append(1)
        if len(calls) - 1 in failing:
            raise OSError(28, "No space left on device")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", replace)


def test_replace_or_restore_success(tmp_path: Path) -> None:
    """Every file gets its new content and the paths are returned in order."""
    outputs = _outputs(tmp_path)
    assert replace_or_restore(outputs) == [o.path for o in outputs]
    assert [o.path.read_bytes() for o in outputs] == [b"new"] * 3
    assert replace_or_restore([]) == []


@pytest.mark.parametrize("fail_at", [0, 1, 2])
def test_replace_or_restore_failure_restores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, fail_at: int
) -> None:
    """A failed write restores the files already replaced and raises BuildError naming the failed file."""
    outputs = _outputs(tmp_path)
    _fail_replace(monkeypatch, {fail_at})
    with pytest.raises(BuildError, match=outputs[fail_at].path.name):
        replace_or_restore(outputs)
    assert [o.path.read_bytes() for o in outputs] == [b"old"] * 3
    assert not records(caplog, logging.WARNING)
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]


def test_replace_or_restore_restore_failure_warns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A file that cannot be restored gets a warning; the others are restored and the failed write is raised."""
    outputs = _outputs(tmp_path)
    # Calls: 0 writes a, 1 writes b, 2 fails on c; then 3 restores b (fails) and 4 restores a.
    _fail_replace(monkeypatch, {2, 3})
    with pytest.raises(BuildError, match=r"c\.opf"):
        replace_or_restore(outputs)
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(outputs[1].path) in warnings[0]
    assert [o.path.read_bytes() for o in outputs] == [b"old", b"new", b"old"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_replace_or_restore_keeps_permissions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Written and restored files keep their permission bits."""
    outputs = _outputs(tmp_path)
    for output in outputs:
        output.path.chmod(0o640)
    replace_or_restore(outputs)
    assert {o.path.stat().st_mode & 0o777 for o in outputs} == {0o640}
    _fail_replace(monkeypatch, {2})
    with pytest.raises(BuildError):
        replace_or_restore([Output(o.path, b"newer", b"new") for o in outputs])
    assert {o.path.stat().st_mode & 0o777 for o in outputs} == {0o640}
    assert [o.path.read_bytes() for o in outputs] == [b"new"] * 3
