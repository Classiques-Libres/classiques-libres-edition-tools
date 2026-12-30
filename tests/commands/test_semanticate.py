# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``semanticate``."""

import logging
import os
import re
import socket
import stat
from pathlib import Path
from string import Formatter
from typing import Any

import pytest
from helpers import assert_one_error, locale_table, make, records, run_fail, run_main, snapshot

from clet.commands import semanticate
from clet.commands.clet_command import CMD_REGISTRY
from clet.lib import batch, semanticator

NS = 'xmlns="http://www.w3.org/1999/xhtml"'
EPUB = 'xmlns:epub="http://www.idpf.org/2007/ops"'
DIRTY = f'<html {NS} xml:lang="fr"><body><p>Le roi Louis XIV.</p></body></html>'
DONE = (
    f'<html {NS} {EPUB} xml:lang="fr"><body><p>Le roi Louis <span epub:type="z3998:roman">XIV</span>.</p></body></html>'
)
MALFORMED = "<html><p></html>"
IGNORED = f'<html {NS} {EPUB} xml:lang="fr"><body epub:type="imprint"><p>Louis XIV.</p></body></html>'


def body(path: Path) -> str:
    """Return the text of a file."""
    return path.read_text(encoding="utf-8")


def test_registered_and_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The command is registered and ``-h`` exits 0 listing its argument."""
    assert CMD_REGISTRY["semanticate"] is semanticate.Semanticate
    run_fail(monkeypatch, 0, ["semanticate", "-h"])
    assert "TARGET" in capsys.readouterr().out


@pytest.mark.parametrize("extra", [[], ["--dry-run", "a.xhtml"]])
def test_usage_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str]
) -> None:
    """No Target and an unknown option are usage errors (exit 2) with usage on stderr; nothing is modified."""
    make(tmp_path, "a.xhtml", DIRTY)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 2, ["semanticate", *extra])
    assert "usage" in capsys.readouterr().err.lower()
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("missing", [["nope.xhtml"], ["nope1.xhtml", "nope2"]])
def test_missing_targets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture, missing: list[str]
) -> None:
    """Each missing Target is one error naming it; exit 1 and no file is modified."""
    make(tmp_path, "a.xhtml", DIRTY)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["semanticate", str(tmp_path / "a.xhtml"), *(str(tmp_path / m) for m in missing)])
    errors = records(caplog, logging.ERROR)
    assert len(errors) == len(missing)
    for name, message in zip(missing, errors, strict=True):
        assert name in message
    assert snapshot(tmp_path) == before


def test_directory_walk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Directories are walked recursively; dot-directories and other suffixes are skipped silently."""
    (tmp_path / "sub").mkdir()
    (tmp_path / ".hid").mkdir()
    deep = make(tmp_path / "sub", "a.xhtml", DIRTY)
    hidden = make(tmp_path / ".hid", "b.xhtml", DIRTY)
    other = make(tmp_path, "c.css", "p{}")
    run_main(monkeypatch, ["semanticate", str(tmp_path)])
    assert "z3998:roman" in body(deep)
    assert body(hidden) == DIRTY
    assert other.read_bytes() == b"p{}"
    assert not records(caplog, logging.WARNING)


def test_unsupported_file_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unsupported file Target is skipped with one warning; the rest is processed."""
    note = make(tmp_path, "note.txt", "hello")
    good = make(tmp_path, "a.xhtml", DIRTY)
    run_main(monkeypatch, ["semanticate", str(note), str(good)])
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert "note.txt" in warnings[0]
    assert note.read_bytes() == b"hello"
    assert "z3998:roman" in body(good)


def test_no_file_found(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An empty directory gives a warning and exit status 0."""
    run_main(monkeypatch, ["semanticate", str(tmp_path)])
    assert records(caplog, logging.WARNING) == [locale_table()[semanticate.__name__]["warning.no-files"]]
    assert not records(caplog, logging.ERROR)


def test_dedup_and_order_with_verbose(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A file reached through several Targets is processed once, in sorted order; ``-v`` gives debug lines."""
    caplog.set_level(logging.DEBUG)
    b, a = make(tmp_path, "b.xhtml", DONE), make(tmp_path, "a.xhtml", DONE)
    run_main(monkeypatch, ["semanticate", str(b), str(a)])
    assert not [m for m in records(caplog, logging.DEBUG) if "semanticating" in m]
    caplog.clear()
    run_main(monkeypatch, ["-v", "semanticate", str(b), str(tmp_path), str(a)])
    lines = [m for m in records(caplog, logging.DEBUG) if "semanticating" in m]
    assert len(lines) == 2
    assert "a.xhtml" in lines[0]
    assert "b.xhtml" in lines[1]


def test_read_error_first_failure_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unreadable file and a later invalid one: only the first is reported; nothing changes."""
    a = make(tmp_path, "a.xhtml", DIRTY)
    b = make(tmp_path, "b.xhtml", b"<p>\xff</p>")
    make(tmp_path, "c.xhtml", DIRTY)
    before = snapshot(tmp_path)
    original = Path.read_bytes

    def read_bytes(self: Path) -> bytes:
        if self.name == "a.xhtml":
            raise PermissionError(13, "Permission denied")
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    run_fail(monkeypatch, 1, ["semanticate", str(tmp_path)])
    assert_one_error(caplog, str(a), "Permission denied")
    assert str(b) not in caplog.text
    monkeypatch.undo()
    assert snapshot(tmp_path) == before


def test_invalid_utf8(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Invalid UTF-8 names the file; later files are not examined."""
    make(tmp_path, "a.xhtml", DIRTY)
    bad = make(tmp_path, "b.xhtml", b"<p>ab\xff</p>")
    make(tmp_path, "c.xhtml", b"\xfe")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["semanticate", str(tmp_path)])
    assert_one_error(caplog, str(bad), "offset 5")
    assert snapshot(tmp_path) == before


def test_empty_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An empty file is an error naming it; nothing is written."""
    make(tmp_path, "a.xhtml", DIRTY)
    empty = make(tmp_path, "b.xhtml", b"")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["semanticate", str(tmp_path)])
    assert_one_error(caplog, str(empty))
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("ignored", [False, True])
def test_malformed_file_stops_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture, ignored: bool
) -> None:
    """A malformed file (also a malformed Ignored_File) stops the run; the earlier file is untouched."""
    make(tmp_path, "a.xhtml", DIRTY)
    content = f'<html {NS} xml:lang="fr"><body epub:type="imprint"><p></body></html>' if ignored else MALFORMED
    bad = make(tmp_path, "b.xhtml", content)
    make(tmp_path, "c.xhtml", MALFORMED)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["semanticate", str(tmp_path)])
    assert_one_error(caplog, str(bad))
    assert snapshot(tmp_path) == before


def test_external_dtd_no_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An external DTD is never fetched: no socket is created."""
    content = f'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://example.invalid/xhtml11.dtd">\n{DIRTY}'
    path = make(tmp_path, "a.xhtml", content)

    def fail(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", fail)
    run_main(monkeypatch, ["semanticate", str(path)])
    assert "z3998:roman" in body(path)


def test_no_root_language(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A root without language is warned about and skipped; the next file is processed."""
    nolang = make(tmp_path, "a.xhtml", f"<html {NS}><body><p>Louis XIV.</p></body></html>")
    blank = make(tmp_path, "b.xhtml", f'<html {NS} lang=" "><body><p>Louis XIV.</p></body></html>')
    good = make(tmp_path, "c.xhtml", DIRTY)
    before = {p: p.read_bytes() for p in (nolang, blank)}
    run_main(monkeypatch, ["semanticate", str(tmp_path)])
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 2
    assert str(nolang) in warnings[0]
    assert str(blank) in warnings[1]
    assert {p: p.read_bytes() for p in (nolang, blank)} == before
    assert "z3998:roman" in body(good)


def test_language_conflict(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Conflicting ``xml:lang`` and ``lang`` warn once, naming both; ``xml:lang`` wins; exit 0."""
    path = make(tmp_path, "a.xhtml", DIRTY.replace('xml:lang="fr"', 'xml:lang="fr" lang="en"'))
    run_main(monkeypatch, ["semanticate", str(path)])
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(path) in warnings[0]
    assert '"fr"' in warnings[0]
    assert '"en"' in warnings[0]
    assert "z3998:roman" in body(path)
    assert not records(caplog, logging.ERROR)


def test_no_body(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A document without ``body`` warns, is left unchanged and does not stop the run."""
    nobody = make(tmp_path, "a.xhtml", f'<html {NS} xml:lang="fr"><head><title>T</title></head></html>')
    good = make(tmp_path, "b.xhtml", DIRTY)
    before = nobody.read_bytes()
    run_main(monkeypatch, ["semanticate", str(tmp_path)])
    assert records(caplog, logging.WARNING) == [
        locale_table()[semanticator.__name__]["warning.no-body"].format(path=nobody)
    ]
    assert nobody.read_bytes() == before
    assert "z3998:roman" in body(good)


def test_epub_prefix_bound_elsewhere(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """``epub`` bound to another namespace is an error naming the file; nothing is written."""
    make(tmp_path, "a.xhtml", DIRTY)
    bad = make(tmp_path, "b.xhtml", DIRTY.replace("<body>", '<body xmlns:epub="urn:other">'))
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["semanticate", str(tmp_path)])
    assert_one_error(caplog, str(bad), "urn:other")
    assert snapshot(tmp_path) == before


def test_result_and_second_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A file is semanticated with one ``xmlns:epub``; a second run rewrites nothing and logs ``info.no-change``."""
    caplog.set_level(logging.INFO)
    path = make(tmp_path, "a.xhtml", DIRTY)
    run_main(monkeypatch, ["semanticate", str(path)])
    result = body(path)
    assert result.count("xmlns:epub") == 1
    assert '<span epub:type="z3998:roman">XIV</span>' in result
    assert records(caplog, logging.INFO) == [
        locale_table()[semanticate.__name__]["info.file-semanticated"].format(path=path)
    ]
    caplog.clear()
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    run_main(monkeypatch, ["semanticate", str(path)])
    assert body(path) == result
    assert path.stat().st_mtime_ns == 1_000_000_000
    assert records(caplog, logging.INFO) == [locale_table()[semanticate.__name__]["info.no-change"]]


def test_ignored_file_skipped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An Ignored_File logs the skip line (debug) and keeps its bytes and mtime."""
    caplog.set_level(logging.DEBUG)
    path = make(tmp_path, "a.xhtml", IGNORED)
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    run_main(monkeypatch, ["-v", "semanticate", str(path)])
    assert path.read_bytes() == IGNORED.encode()
    assert path.stat().st_mtime_ns == 1_000_000_000
    skip = locale_table()[semanticate.__name__]["debug.skip-ignored"].format(path=path)
    assert skip in records(caplog, logging.DEBUG)


def test_info_lines_in_order(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """One info line per rewritten file in order, none for the unchanged one."""
    caplog.set_level(logging.INFO)
    make(tmp_path, "a.xhtml", DIRTY)
    make(tmp_path, "b.xhtml", DONE)
    make(tmp_path, "c.xhtml", DIRTY)
    run_main(monkeypatch, ["semanticate", str(tmp_path)])
    infos = records(caplog, logging.INFO)
    assert len(infos) == 2
    assert "a.xhtml" in infos[0]
    assert "c.xhtml" in infos[1]


def test_unchanged_keeps_mtime(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A file with nothing to change is not written: same bytes, same mtime."""
    path = make(tmp_path, "a.xhtml", DONE)
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    run_main(monkeypatch, ["semanticate", str(path)])
    assert path.read_bytes() == DONE.encode()
    assert path.stat().st_mtime_ns == 1_000_000_000


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_permissions_kept_no_temp_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A rewritten file keeps its permission bits and no temporary file is left."""
    path = make(tmp_path, "a.xhtml", DIRTY)
    path.chmod(0o640)
    run_main(monkeypatch, ["semanticate", str(path)])
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert [p.name for p in tmp_path.iterdir()] == ["a.xhtml"]


def test_write_failure_second_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A failed replacement of the second file stops the run, keeps later files, leaves no temp file."""
    caplog.set_level(logging.INFO)
    a, b, c = (make(tmp_path, f"{n}.xhtml", DIRTY) for n in "abc")
    before = snapshot(tmp_path)
    original = Path.replace

    def replace(self: Path, target: Any) -> Path:
        if Path(target).name == "b.xhtml":
            raise OSError(5, "disk full")
        return original(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    run_fail(monkeypatch, 1, ["semanticate", str(tmp_path)])
    assert_one_error(caplog, str(b), "disk full")
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert str(a) in warnings[0]
    assert str(c) not in warnings[0]
    assert "z3998:roman" in body(a)
    after = snapshot(tmp_path)
    assert after["b.xhtml"] == before["b.xhtml"]
    assert after["c.xhtml"] == before["c.xhtml"]
    assert set(after) == {"a.xhtml", "b.xhtml", "c.xhtml"}
    assert not records(caplog, logging.INFO)


def test_write_failure_first_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """When the first write fails, the report says no file was rewritten."""
    make(tmp_path, "a.xhtml", DIRTY)
    before = snapshot(tmp_path)

    def replace(self: Path, target: Any) -> Path:
        raise OSError(5, "disk full")

    monkeypatch.setattr(Path, "replace", replace)
    run_fail(monkeypatch, 1, ["semanticate", str(tmp_path)])
    assert records(caplog, logging.WARNING) == [locale_table()[batch.__name__]["warning.none-rewritten"]]
    assert snapshot(tmp_path) == before


def test_no_print_in_module() -> None:
    """The command module reports through logging, never ``print(``."""
    assert "print(" not in Path(str(semanticate.__file__)).read_text(encoding="utf-8")


def _placeholders(text: str) -> set[str]:
    """Return the field names used in a format string."""
    return {name for _, name, _, _ in Formatter().parse(text) if name is not None}


@pytest.mark.parametrize("module", [semanticate, semanticator], ids=lambda m: m.__name__)
def test_locale_keys_and_placeholders(module: Any) -> None:
    """Every key used exists in en and fr with the same placeholders; both tables have the same keys."""
    en, fr = locale_table("en")[module.__name__], locale_table("fr")[module.__name__]
    source = Path(str(module.__file__)).read_text(encoding="utf-8")
    used = set(re.findall(r"\b_\(\s*\"([^\"]+)\"", source))
    assert used
    assert used <= en.keys()
    assert en.keys() == fr.keys()
    for key in en:
        assert _placeholders(en[key]) == _placeholders(fr[key]), key
