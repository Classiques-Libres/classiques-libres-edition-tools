# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``clean``."""

import copy
import logging
import os
from pathlib import Path
from typing import Any

import pytest
from helpers import assert_one_error, locale_table, make, records, run_fail, run_main, snapshot

from clet import i18n
from clet.commands import clean
from clet.commands.clet_command import CMD_REGISTRY
from clet.i18n import system_language, translation_table
from clet.lib import files

CLEAN = '<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml">\n\t<body>\n\t\t<p>un</p>\n\t</body>\n</html>\n'
DIRTY = '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>un</p></body></html>'
MALFORMED = "<html><p></html>"


def test_registered_and_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The command is registered as ``clean`` and ``-h`` prints its help."""
    assert CMD_REGISTRY["clean"] is clean.Clean
    run_fail(monkeypatch, 0, ["clean", "-h"])
    out = capsys.readouterr().out
    assert "targets" in out


def test_no_target(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """No Target is a usage error (exit 2) and nothing is modified."""
    make(tmp_path, "a.xhtml", DIRTY)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 2, ["clean"])
    assert "usage" in capsys.readouterr().err.lower()
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("missing", [["nope.xhtml"], ["nope1.xhtml", "nope2"]])
def test_missing_targets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture, missing: list[str]
) -> None:
    """Each missing Target is one error naming it; exit 1 and no file is modified."""
    make(tmp_path, "a.xhtml", DIRTY)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["clean", str(tmp_path / "a.xhtml"), *(str(tmp_path / m) for m in missing)])
    errors = records(caplog, logging.ERROR)
    assert len(errors) == len(missing)
    for name, message in zip(missing, errors, strict=True):
        assert name in message
    assert snapshot(tmp_path) == before


def test_unsupported_file_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unsupported file Target is skipped with one warning; the rest is processed."""
    caplog.set_level(logging.INFO)
    note = make(tmp_path, "note.txt", "hello")
    good = make(tmp_path, "a.xhtml", DIRTY)
    run_main(monkeypatch, ["clean", str(note), str(good)])
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert "note.txt" in warnings[0]
    assert note.read_bytes() == b"hello"
    assert good.read_text(encoding="utf-8") == CLEAN


def test_no_file_found(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An empty directory gives a warning and exit status 0."""
    run_main(monkeypatch, ["clean", str(tmp_path)])
    assert records(caplog, logging.WARNING) == [locale_table()[clean.__name__]["warning.no-files"]]
    assert not records(caplog, logging.ERROR)


def test_verbose_debug_lines(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """``-v`` gives one debug line per file in processing order; no such line without it."""
    caplog.set_level(logging.INFO)
    b, a = make(tmp_path, "b.xhtml", CLEAN), make(tmp_path, "a.xhtml", CLEAN)
    run_main(monkeypatch, ["clean", str(b), str(a)])
    assert not [m for m in records(caplog, logging.DEBUG) if "cleaning" in m]
    caplog.clear()
    caplog.set_level(logging.DEBUG)
    run_main(monkeypatch, ["-v", "clean", str(b), str(a)])
    lines = [m for m in records(caplog, logging.DEBUG) if "cleaning" in m]
    assert len(lines) == 2
    assert "a.xhtml" in lines[0]
    assert "b.xhtml" in lines[1]


@pytest.mark.parametrize(
    "content",
    [b"\xef\xbb\xbf" + CLEAN.encode(), CLEAN.replace("\n", "\r\n").encode()],
    ids=["bom-only", "crlf-only"],
)
def test_bom_or_crlf_only_rewritten(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, content: bytes) -> None:
    """A file differing only by a BOM or by CR characters is rewritten."""
    path = make(tmp_path, "a.xhtml", content)
    run_main(monkeypatch, ["clean", str(path)])
    assert path.read_bytes() == CLEAN.encode()


def test_unchanged_keeps_mtime(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An already clean file is not written: same bytes, same mtime, no info line."""
    caplog.set_level(logging.INFO)
    path = make(tmp_path, "a.xhtml", CLEAN)
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    run_main(monkeypatch, ["clean", str(path)])
    assert path.read_bytes() == CLEAN.encode()
    assert path.stat().st_mtime_ns == 1_000_000_000
    assert not records(caplog, logging.INFO)


def test_read_error_first_failure_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unreadable file and a later invalid one: only the first is reported; nothing changes."""
    a, b, c = (
        make(tmp_path, "a.xhtml", DIRTY),
        make(tmp_path, "b.xhtml", b"<p>\xff</p>"),
        make(tmp_path, "c.xhtml", DIRTY),
    )
    before = snapshot(tmp_path)
    original = Path.read_bytes

    def read_bytes(self: Path) -> bytes:
        if self.name == "a.xhtml":
            raise PermissionError(13, "Permission denied")
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    run_fail(monkeypatch, 1, ["clean", str(tmp_path)])
    assert_one_error(caplog, str(a), "Permission denied")
    assert str(b) not in caplog.text
    monkeypatch.undo()
    assert snapshot(tmp_path) == before
    assert c.exists()


def test_invalid_utf8(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Invalid UTF-8 names the file and the offset of the first bad byte; later files are not examined."""
    make(tmp_path, "a.xhtml", DIRTY)
    bad = make(tmp_path, "b.xhtml", b"<p>ab\xff</p>")
    make(tmp_path, "c.xhtml", b"\xfe")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["clean", str(tmp_path)])
    assert_one_error(caplog, str(bad), "offset 5")
    assert snapshot(tmp_path) == before


def test_malformed_second_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A malformed second file leaves the first, which needs rewriting, untouched."""
    make(tmp_path, "a.xhtml", DIRTY)
    bad = make(tmp_path, "b.xhtml", MALFORMED)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["clean", str(tmp_path)])
    assert_one_error(caplog, str(bad))
    assert snapshot(tmp_path) == before


def test_info_line_per_rewritten_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """One info line per rewritten file in order, none for the unchanged one."""
    caplog.set_level(logging.INFO)
    make(tmp_path, "a.xhtml", DIRTY)
    make(tmp_path, "b.xhtml", CLEAN)
    make(tmp_path, "c.css", "p{color:red}")
    run_main(monkeypatch, ["clean", str(tmp_path)])
    infos = records(caplog, logging.INFO)
    assert len(infos) == 2
    assert "a.xhtml" in infos[0]
    assert "c.css" in infos[1]
    assert not any("b.xhtml" in m for m in infos)


def test_write_failure_second_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A failed replacement of the second rewritten file stops the run, keeps later files, leaves no temp file."""
    caplog.set_level(logging.INFO)
    a, b, c = (make(tmp_path, f"{n}.xhtml", DIRTY) for n in "abc")
    before = snapshot(tmp_path)
    original = Path.replace

    def replace(self: Path, target: Any) -> Path:
        if Path(target).name == "b.xhtml":
            raise OSError(5, "disk full")
        return original(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    run_fail(monkeypatch, 1, ["clean", str(tmp_path)])
    assert_one_error(caplog, str(b), "disk full")
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(a) in warnings[0]
    assert str(c) not in warnings[0]
    assert a.read_text(encoding="utf-8") == CLEAN
    after = snapshot(tmp_path)
    assert after["b.xhtml"] == before["b.xhtml"]
    assert after["c.xhtml"] == before["c.xhtml"]
    assert set(after) == {"a.xhtml", "b.xhtml", "c.xhtml"}
    assert not records(caplog, logging.INFO)
    assert c.exists()


def test_french_messages(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """With the ``fr`` locale the command and library messages come from fr.json."""
    monkeypatch.setattr(i18n, "system_language", lambda: "fr")
    fr = locale_table("fr")
    missing = tmp_path / "nope.xhtml"
    bad = make(tmp_path, "bad.xhtml", b"\xff")
    run_fail(monkeypatch, 1, ["clean", str(missing)])
    assert records(caplog, logging.ERROR) == [fr[clean.__name__]["error.target-missing"].format(path=missing)]
    caplog.clear()
    run_fail(monkeypatch, 1, ["clean", str(bad)])
    assert records(caplog, logging.ERROR) == [fr[files.__name__]["error.invalid-utf8"].format(path=bad, offset=0)]


def test_english_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An unknown language and a key missing from ``fr`` both give the English text."""
    en = locale_table("en")[clean.__name__]["error.target-missing"]
    missing = tmp_path / "nope.xhtml"
    # The real (uncached) lookup of the system locale, fed a language that has no locale file.
    monkeypatch.setattr("locale.getlocale", lambda: ("de_DE", "UTF-8"))
    monkeypatch.setattr(i18n, "system_language", system_language.__wrapped__)
    run_fail(monkeypatch, 1, ["clean", str(missing)])
    assert records(caplog, logging.ERROR) == [en.format(path=missing)]
    caplog.clear()
    fr = copy.deepcopy(locale_table("fr"))
    del fr[clean.__name__]["error.target-missing"]

    def table(lang: str) -> dict[str, Any]:
        return fr if lang == "fr" else translation_table(lang)

    monkeypatch.setattr(i18n, "translation_table", table)
    monkeypatch.setattr(i18n, "system_language", lambda: "fr")
    run_fail(monkeypatch, 1, ["clean", str(missing)])
    assert records(caplog, logging.ERROR) == [en.format(path=missing)]
