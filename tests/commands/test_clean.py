# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``clean``."""

import copy
import json
import logging
import os
import re
import string
import sys
from importlib import resources
from pathlib import Path
from typing import Any

import pytest

from clet import cli
from clet.commands import clean
from clet.commands.clet_command import CMD_REGISTRY
from clet.i18n import TRANSLATION_TABLES, I18n
from clet.lib import cleaner, css_formatter

CLEAN = '<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml">\n\t<body>\n\t\t<p>un</p>\n\t</body>\n</html>\n'
DIRTY = '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>un</p></body></html>'
MALFORMED = "<html><p></html>"


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str, global_flags: tuple[str, ...] = ()) -> None:
    """Run ``cli.main()`` for the ``clean`` sub-command with the given command-line arguments."""
    monkeypatch.setattr(sys, "argv", ["clet", *global_flags, "clean", *args])
    cli.main()


def run_fail(monkeypatch: pytest.MonkeyPatch, code: int, *args: str) -> None:
    """Run clean and assert it exits with ``code``."""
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


def test_registered_and_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The command is registered as ``clean`` and ``-h`` prints its help."""
    assert CMD_REGISTRY["clean"] is clean.Clean
    run_fail(monkeypatch, 0, "-h")
    out = capsys.readouterr().out
    assert "targets" in out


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


def test_unsupported_file_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unsupported file Target is skipped with one warning; the rest is processed."""
    caplog.set_level(logging.INFO)
    note = make(tmp_path, "note.txt", "hello")
    good = make(tmp_path, "a.xhtml")
    run_main(monkeypatch, str(note), str(good))
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert "note.txt" in warnings[0]
    assert note.read_bytes() == b"hello"
    assert good.read_text(encoding="utf-8") == CLEAN


def test_no_file_found(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An empty directory gives a warning and exit status 0."""
    run_main(monkeypatch, str(tmp_path))
    assert records(caplog, logging.WARNING) == [clean._("warning.no-files")]  # pyright: ignore[reportPrivateUsage]
    assert not records(caplog, logging.ERROR)


def test_verbose_debug_lines(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """``-v`` gives one debug line per file in processing order; no such line without it."""
    caplog.set_level(logging.INFO)
    b, a = make(tmp_path, "b.xhtml", CLEAN), make(tmp_path, "a.xhtml", CLEAN)
    run_main(monkeypatch, str(b), str(a))
    assert not [m for m in records(caplog, logging.DEBUG) if "cleaning" in m]
    caplog.clear()
    caplog.set_level(logging.DEBUG)
    run_main(monkeypatch, str(b), str(a), global_flags=("-v",))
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
    run_main(monkeypatch, str(path))
    assert path.read_bytes() == CLEAN.encode()


def test_unchanged_keeps_mtime(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An already clean file is not written: same bytes, same mtime, no info line."""
    caplog.set_level(logging.INFO)
    path = make(tmp_path, "a.xhtml", CLEAN)
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    run_main(monkeypatch, str(path))
    assert path.read_bytes() == CLEAN.encode()
    assert path.stat().st_mtime_ns == 1_000_000_000
    assert not records(caplog, logging.INFO)


def test_read_error_first_failure_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unreadable file and a later invalid one: only the first is reported; nothing changes."""
    a, b, c = make(tmp_path, "a.xhtml"), make(tmp_path, "b.xhtml", b"<p>\xff</p>"), make(tmp_path, "c.xhtml")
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
    assert c.exists()


def test_invalid_utf8(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Invalid UTF-8 names the file and the offset of the first bad byte; later files are not examined."""
    make(tmp_path, "a.xhtml")
    bad = make(tmp_path, "b.xhtml", b"<p>ab\xff</p>")
    make(tmp_path, "c.xhtml", b"\xfe")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path))
    assert_one_error(caplog, str(bad), "offset 5")
    assert snapshot(tmp_path) == before


def test_malformed_second_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A malformed second file leaves the first, which needs rewriting, untouched."""
    make(tmp_path, "a.xhtml")
    bad = make(tmp_path, "b.xhtml", MALFORMED)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path))
    assert_one_error(caplog, str(bad))
    assert snapshot(tmp_path) == before


def test_info_line_per_rewritten_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """One info line per rewritten file in order, none for the unchanged one."""
    caplog.set_level(logging.INFO)
    make(tmp_path, "a.xhtml")
    make(tmp_path, "b.xhtml", CLEAN)
    make(tmp_path, "c.css", "p{color:red}")
    run_main(monkeypatch, str(tmp_path))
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
    assert a.read_text(encoding="utf-8") == CLEAN
    after = snapshot(tmp_path)
    assert after["b.xhtml"] == before["b.xhtml"]
    assert after["c.xhtml"] == before["c.xhtml"]
    assert set(after) == {"a.xhtml", "b.xhtml", "c.xhtml"}
    assert not records(caplog, logging.INFO)
    assert c.exists()


def _locale(lang: str) -> dict[str, Any]:
    """Load a locale file."""
    return json.loads(resources.files("clet.locales").joinpath(f"{lang}.json").read_text(encoding="utf-8"))


def test_french_messages(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """With the ``fr`` locale the command and library messages come from fr.json."""
    monkeypatch.setattr(clean, "_", I18n(clean.__name__, "fr").gettranslation)
    monkeypatch.setattr(cleaner, "_", I18n(cleaner.__name__, "fr").gettranslation)
    fr = _locale("fr")
    missing = tmp_path / "nope.xhtml"
    bad = make(tmp_path, "bad.xhtml", b"\xff")
    run_fail(monkeypatch, 1, str(missing))
    assert records(caplog, logging.ERROR) == [fr[clean.__name__]["error.target-missing"].format(path=missing)]
    caplog.clear()
    run_fail(monkeypatch, 1, str(bad))
    assert records(caplog, logging.ERROR) == [fr[cleaner.__name__]["error.invalid-utf8"].format(path=bad, offset=0)]


def test_english_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """An unknown language and a key missing from ``fr`` both give the English text."""
    en = _locale("en")[clean.__name__]["error.target-missing"]
    missing = tmp_path / "nope.xhtml"
    monkeypatch.setattr(clean, "_", I18n(clean.__name__, "de").gettranslation)
    run_fail(monkeypatch, 1, str(missing))
    assert records(caplog, logging.ERROR) == [en.format(path=missing)]
    caplog.clear()
    fr = copy.deepcopy(_locale("fr"))
    del fr[clean.__name__]["error.target-missing"]
    monkeypatch.setitem(TRANSLATION_TABLES, "fr", fr)
    monkeypatch.setattr(clean, "_", I18n(clean.__name__, "fr").gettranslation)
    run_fail(monkeypatch, 1, str(missing))
    assert records(caplog, logging.ERROR) == [en.format(path=missing)]


MODULES = (clean, cleaner, css_formatter)


def _used_keys(module: Any) -> set[str]:
    """Return the translation keys of the module namespace used in its source."""
    source = Path(module.__file__).read_text(encoding="utf-8")
    keys = set(re.findall(r'\b_\(\s*"([^"]+)"\s*\)', source))
    return keys | set(re.findall(r'fail\(\s*"(reason\.[^"]+)"', source))


def _fields(text: str) -> set[str]:
    """Return the named placeholders of a message."""
    return {name for _lit, name, _spec, _conv in string.Formatter().parse(text) if name}


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_locale_keys_complete(module: Any) -> None:
    """Every key the module uses exists in en and fr with the same placeholders."""
    en, fr = _locale("en")[module.__name__], _locale("fr")[module.__name__]
    keys = _used_keys(module)
    assert keys
    for key in keys:
        assert key in en, key
        assert key in fr, key
    for key in en.keys() | fr.keys():
        assert _fields(en[key]) == _fields(fr[key]), key


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_no_print(module: Any) -> None:
    """The module source never calls ``print``."""
    assert "print(" not in Path(module.__file__).read_text(encoding="utf-8")
