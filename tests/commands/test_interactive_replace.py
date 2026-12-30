# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``interactive-replace``."""

import io
import logging
import os
import shutil
from pathlib import Path

import pytest
from helpers import assert_one_error, locale_table, make, records, run_fail, run_main, snapshot

from clet.commands import interactive_replace
from clet.commands.clet_command import CMD_REGISTRY

CONTENT = "<p>a1</p>\n<p>a2</p>\n<p>a3</p>\n"
REGEX = r"a(\d)"
TEMPLATE = r"X\1"
CMD = "interactive-replace"
UPPER = r"A(\d)"


def feed(monkeypatch: pytest.MonkeyPatch, answers: str) -> None:
    """Replace ``sys.stdin`` with a stream holding ``answers``."""
    monkeypatch.setattr("sys.stdin", io.StringIO(answers))


def run(monkeypatch: pytest.MonkeyPatch, answers: str, *argv: str) -> None:
    """Run the command after ``clet`` with scripted ``answers`` on standard input."""
    feed(monkeypatch, answers)
    run_main(monkeypatch, list(argv))


def fail(monkeypatch: pytest.MonkeyPatch, code: int, answers: str, *argv: str) -> None:
    """Run the command, expecting exit ``code``."""
    feed(monkeypatch, answers)
    run_fail(monkeypatch, code, list(argv))


def aged(path: Path) -> int:
    """Set an old modification time on ``path`` and return it, to detect later writes."""
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    return path.stat().st_mtime_ns


def assert_clean(capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture) -> None:
    """Assert that no traceback reached the output, the error stream or the log records."""
    out = capsys.readouterr()
    assert "Traceback" not in out.out + out.err
    assert all(r.exc_info is None for r in caplog.records)


def test_registered_and_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The command is registered and ``-h`` lists its arguments and flags."""
    assert CMD_REGISTRY[CMD] is interactive_replace.InteractiveReplace
    run_fail(monkeypatch, 0, [CMD, "-h"])
    out = capsys.readouterr().out
    for word in ("regex", "replace", "TARGET", "--dot-all", "--ignore-case", "--multiline", "-d", "-i", "-m"):
        assert word in out


@pytest.mark.parametrize("argv", [[], ["a"], ["a", "b"], ["--bogus", "a", "b", "c"]])
def test_usage_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    """Fewer than three positionals or an unknown option is a usage error (exit 2); nothing is read or written."""
    make(tmp_path, "a.xhtml", CONTENT)
    before = snapshot(tmp_path)
    stdin = io.StringIO("y\n")
    monkeypatch.setattr("sys.stdin", stdin)
    run_fail(monkeypatch, 2, [CMD, *argv])
    assert "usage" in capsys.readouterr().err.lower()
    assert stdin.tell() == 0
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ("y\ny\ny\n", "<p>X1</p>\n<p>X2</p>\n<p>X3</p>\n"),
        ("n\nn\nn\n", CONTENT),
        ("y\na\n", "<p>X1</p>\n<p>X2</p>\n<p>X3</p>\n"),
        ("n\nr\n", CONTENT),
        ("y\nr\n", "<p>X1</p>\n<p>a2</p>\n<p>a3</p>\n"),
        ("y\nq\n", "<p>X1</p>\n<p>a2</p>\n<p>a3</p>\n"),
        ("n\nq\n", CONTENT),
        ("Y\nN\nA\n", "<p>X1</p>\n<p>a2</p>\n<p>X3</p>\n"),
        ("  y \nN\nR\n", "<p>X1</p>\n<p>a2</p>\n<p>a3</p>\n"),
        ("Q\n", CONTENT),
    ],
)
def test_answers(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    answers: str,
    expected: str,
) -> None:
    """Each Answer, in both cases, selects the replaced Matches; an unchanged file is not written."""
    path = make(tmp_path, "a.xhtml", CONTENT)
    mtime = aged(path)
    run(monkeypatch, answers, CMD, REGEX, TEMPLATE, str(path))
    assert path.read_text(encoding="utf-8") == expected
    if expected == CONTENT:
        assert path.stat().st_mtime_ns == mtime
        assert not [m for m in records(caplog, logging.INFO) if m.startswith("wrote")]
    out = capsys.readouterr().out
    assert "3 matches" in out
    assert "line 1, match 1 of 3" in out
    assert "-    1 | <p>[[a1]]</p>" in out
    assert "+    1 | <p>[[X1]]</p>" in out
    assert_clean(capsys, caplog)


def test_quit_keeps_earlier_files_and_skips_later(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``q`` writes the current file with its accepted Matches, keeps earlier files and leaves later ones alone."""
    a, b, c = (make(tmp_path, f"{n}.xhtml", CONTENT) for n in "abc")
    mtime = aged(c)
    run(monkeypatch, "a\ny\nq\n", CMD, REGEX, TEMPLATE, str(tmp_path))
    assert a.read_text(encoding="utf-8") == "<p>X1</p>\n<p>X2</p>\n<p>X3</p>\n"
    assert b.read_text(encoding="utf-8") == "<p>X1</p>\n<p>a2</p>\n<p>a3</p>\n"
    assert c.read_bytes() == CONTENT.encode()
    assert c.stat().st_mtime_ns == mtime


def test_invalid_then_valid_answer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Invalid and empty answers repeat the Prompt without repeating the display or recording a Decision."""
    path = make(tmp_path, "a.xhtml", "<p>a1</p>\n")
    run(monkeypatch, "x\n\nyes\ny\n", CMD, REGEX, TEMPLATE, str(path))
    table = locale_table()["clet.lib.interactive_replacer"]
    out = capsys.readouterr().out
    assert out.count(table["invalid-answer"]) == 3
    assert out.count(table["prompt"]) == 4
    assert out.count("match 1 of 1") == 1
    assert path.read_text(encoding="utf-8") == "<p>X1</p>\n"


def test_end_of_input_mid_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """End of input acts as ``q``: decisions so far are saved, later files are untouched, status 0."""
    a = make(tmp_path, "a.xhtml", CONTENT)
    b = make(tmp_path, "b.xhtml", CONTENT)
    mtime = aged(b)
    run(monkeypatch, "y\n", CMD, REGEX, TEMPLATE, str(tmp_path))
    assert a.read_text(encoding="utf-8") == "<p>X1</p>\n<p>a2</p>\n<p>a3</p>\n"
    assert b.read_bytes() == CONTENT.encode()
    assert b.stat().st_mtime_ns == mtime


class Interrupting(io.StringIO):
    """Input stream that returns its content, then raises ``KeyboardInterrupt``."""

    def readline(self, size: int = -1, /) -> str:
        """Return the next line, or raise ``KeyboardInterrupt`` at the end."""
        line = super().readline(size)
        if not line:
            raise KeyboardInterrupt
        return line


def test_interrupt(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An interrupt saves the decisions made, logs one warning and exits with status 130."""
    a = make(tmp_path, "a.xhtml", CONTENT)
    b = make(tmp_path, "b.xhtml", CONTENT)
    monkeypatch.setattr("sys.stdin", Interrupting("y\n"))
    run_fail(monkeypatch, 130, [CMD, REGEX, TEMPLATE, str(tmp_path)])
    assert a.read_text(encoding="utf-8") == "<p>X1</p>\n<p>a2</p>\n<p>a3</p>\n"
    assert b.read_bytes() == CONTENT.encode()
    assert records(caplog, logging.WARNING) == ["interrupted."]
    assert not records(caplog, logging.ERROR)
    assert_clean(capsys, caplog)


@pytest.mark.parametrize(
    "order",
    [
        ("-i", "R", "T", "P"),
        ("R", "T", "-i", "P"),
        ("R", "-i", "T", "P"),
        ("R", "T", "P", "-i"),
        ("-m", "-i", "R", "T", "P", "-d"),
    ],
)
def test_flags_any_position(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, order: tuple[str, ...]) -> None:
    """Flags may come before, between and after the positionals."""
    path = make(tmp_path, "a.xhtml", CONTENT)
    names = {"R": UPPER, "T": TEMPLATE, "P": str(path)}
    run(monkeypatch, "a\n", CMD, *(names.get(a, a) for a in order))
    assert path.read_text(encoding="utf-8") == "<p>X1</p>\n<p>X2</p>\n<p>X3</p>\n"


@pytest.mark.parametrize(
    ("flag", "regex", "content", "expected"),
    [
        (None, "a.b", "a\nb", "a\nb"),
        ("-d", "a.b", "a\nb", "Z"),
        (None, "^b", "a\nb", "a\nb"),
        ("-m", "^b", "a\nb", "a\nZ"),
        (None, "A", "a", "a"),
        ("--ignore-case", "A", "a", "Z"),
    ],
)
def test_flags_effect(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str | None, regex: str, content: str, expected: str
) -> None:
    """Each flag changes matching as in ``re``."""
    path = make(tmp_path, "a.xhtml", content)
    run(monkeypatch, "a\n", CMD, *([flag] if flag else []), regex, "Z", str(path))
    assert path.read_text(encoding="utf-8") == expected


@pytest.mark.parametrize(
    ("regex", "template"),
    [("(", "x"), ("a[", "x"), (r"a(\d)", r"\g<9>"), (r"a(\d)", r"\q"), (r"a(?P<n>\d)", r"\g<m>")],
)
def test_bad_pattern_or_template(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    regex: str,
    template: str,
) -> None:
    """A bad regex or template is one error and exit 1; a missing Target is not even checked."""
    make(tmp_path, "a.xhtml", CONTENT)
    before = snapshot(tmp_path)
    fail(monkeypatch, 1, "y\n", CMD, regex, template, str(tmp_path / "a.xhtml"), str(tmp_path / "nope.xhtml"))
    assert_one_error(caplog)
    assert "nope" not in records(caplog, logging.ERROR)[0]
    assert snapshot(tmp_path) == before
    assert "match" not in capsys.readouterr().out
    assert_clean(capsys, caplog)


def test_bad_pattern_reports_position(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The regex error names the ``re`` message and the character position."""
    fail(monkeypatch, 1, "", CMD, "ab(", "x", str(tmp_path))
    assert_one_error(caplog, "missing ), unterminated subpattern", "position 2")


def test_missing_targets(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Each missing Target is one error naming it, in order; no prompt is shown and no file changes."""
    make(tmp_path, "a.xhtml", CONTENT)
    before = snapshot(tmp_path)
    fail(
        monkeypatch,
        1,
        "y\n",
        CMD,
        REGEX,
        TEMPLATE,
        str(tmp_path / "n2"),
        str(tmp_path / "a.xhtml"),
        str(tmp_path / "n1"),
    )
    errors = records(caplog, logging.ERROR)
    assert len(errors) == 2
    assert "n2" in errors[0]
    assert "n1" in errors[1]
    assert snapshot(tmp_path) == before
    assert "matches" not in capsys.readouterr().out


def test_unsupported_file_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An unsupported file Target is skipped with one warning; the rest is processed."""
    note = make(tmp_path, "note.txt", "a1")
    good = make(tmp_path, "a.xhtml", "a1")
    run(monkeypatch, "y\n", CMD, REGEX, TEMPLATE, str(note), str(good))
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 1
    assert "note.txt" in warnings[0]
    assert note.read_bytes() == b"a1"
    assert good.read_bytes() == b"X1"


def test_only_unsupported_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """With only an unsupported file there are two warnings (skipped, no file) and status 0."""
    note = make(tmp_path, "note.txt", "a1")
    run(monkeypatch, "", CMD, REGEX, TEMPLATE, str(note))
    warnings = records(caplog, logging.WARNING)
    assert len(warnings) == 2
    assert "note.txt" in warnings[0]
    assert warnings[1] == locale_table()[interactive_replace.__name__]["warning.no-files"]
    assert note.read_bytes() == b"a1"


def test_no_file_found(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An empty directory gives one warning, no prompt and status 0."""
    run(monkeypatch, "", CMD, REGEX, TEMPLATE, str(tmp_path))
    assert records(caplog, logging.WARNING) == [locale_table()[interactive_replace.__name__]["warning.no-files"]]
    assert not records(caplog, logging.ERROR)
    assert "matches" not in capsys.readouterr().out


def test_no_match(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Without a match: one warning, status 0, no header, no prompt, file untouched."""
    path = make(tmp_path, "a.xhtml", "nothing")
    mtime = aged(path)
    run(monkeypatch, "", CMD, REGEX, TEMPLATE, str(path))
    assert records(caplog, logging.WARNING) == ["no match found."]
    assert "0 replacements in 0 files." in records(caplog, logging.INFO)
    assert "matches" not in capsys.readouterr().out
    assert path.read_bytes() == b"nothing"
    assert path.stat().st_mtime_ns == mtime


def test_no_match_with_invalid_utf8(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An unreadable file is one error naming it and offset; the others are processed; status 1."""
    bad = make(tmp_path, "a.xhtml", b"ok\xff")
    good = make(tmp_path, "b.xhtml", "nothing")
    mtime = aged(bad)
    fail(monkeypatch, 1, "", CMD, REGEX, TEMPLATE, str(tmp_path))
    assert_one_error(caplog, "a.xhtml", "offset 2")
    assert records(caplog, logging.WARNING) == ["no match found."]
    assert bad.read_bytes() == b"ok\xff"
    assert bad.stat().st_mtime_ns == mtime
    assert good.read_bytes() == b"nothing"
    assert_clean(capsys, caplog)


def test_read_error_keeps_other_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """After a read error the next file is processed and written; the status is 1."""
    make(tmp_path, "a.xhtml", b"\xff")
    good = make(tmp_path, "b.xhtml", "a1")
    fail(monkeypatch, 1, "y\n", CMD, REGEX, TEMPLATE, str(tmp_path))
    assert good.read_bytes() == b"X1"
    assert_one_error(caplog, "a.xhtml")


def test_bom_and_crlf_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The BOM and CRLF line endings are kept byte for byte and not shown."""
    path = make(tmp_path, "a.xhtml", b"\xef\xbb\xbf<p>a1</p>\r\n<p>a2</p>\r\n")
    run(monkeypatch, "y\nn\n", CMD, REGEX, TEMPLATE, str(path))
    assert path.read_bytes() == b"\xef\xbb\xbf<p>X1</p>\r\n<p>a2</p>\r\n"
    assert "\r" not in capsys.readouterr().out


def test_duplicate_targets_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A file reached through several Targets is offered once."""
    path = make(tmp_path, "a.xhtml", "a1")
    run(monkeypatch, "y\n", CMD, REGEX, TEMPLATE, str(path), str(tmp_path), str(path))
    assert capsys.readouterr().out.count("1 matches") == 1
    assert path.read_bytes() == b"X1"


def test_dot_directories_skipped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Hidden subdirectories are skipped silently; a hidden Target directory is processed."""
    (tmp_path / ".hid").mkdir()
    (tmp_path / "sub").mkdir()
    hidden = make(tmp_path / ".hid", "a.xhtml", "a1")
    deep = make(tmp_path / "sub", "a.xhtml", "a1")
    other = make(tmp_path, "c.css", "a1")
    run(monkeypatch, "y\ny\n", CMD, REGEX, TEMPLATE, str(tmp_path))
    assert deep.read_bytes() == b"X1"
    assert hidden.read_bytes() == b"a1"
    assert other.read_bytes() == b"a1"
    assert not records(caplog, logging.WARNING)
    run(monkeypatch, "y\n", CMD, REGEX, TEMPLATE, str(tmp_path / ".hid"))
    assert hidden.read_bytes() == b"X1"


def test_verbose_debug_lines(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """``-v`` logs one debug line per file, in order; without it there is none."""
    make(tmp_path, "b.xhtml", "none")
    make(tmp_path, "a.xhtml", "none")
    caplog.set_level(logging.DEBUG)
    run(monkeypatch, "", "-v", CMD, REGEX, TEMPLATE, str(tmp_path))
    lines = [m for m in records(caplog, logging.DEBUG) if ".xhtml" in m]
    assert len(lines) == 2
    assert "a.xhtml" in lines[0]
    assert "b.xhtml" in lines[1]
    caplog.clear()
    run(monkeypatch, "", CMD, REGEX, TEMPLATE, str(tmp_path))
    assert not [m for m in records(caplog, logging.DEBUG) if ".xhtml" in m]


def test_quiet_still_shows_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The display and Prompt are written with ``-q``."""
    path = make(tmp_path, "a.xhtml", "a1")
    run(monkeypatch, "y\n", "-q", CMD, REGEX, TEMPLATE, str(path))
    out = capsys.readouterr().out
    assert "1 matches" in out
    assert locale_table()["clet.lib.interactive_replacer"]["prompt"] in out
    assert path.read_bytes() == b"X1"


def test_summary_counts(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """One info line per written file and one summary with the totals; unchanged files are not counted."""
    a = make(tmp_path, "a.xhtml", CONTENT)
    make(tmp_path, "b.xhtml", CONTENT)
    c = make(tmp_path, "c.xhtml", "a1")
    run(monkeypatch, "y\nn\ny\nr\ny\n", CMD, REGEX, TEMPLATE, str(tmp_path))
    infos = records(caplog, logging.INFO)
    assert [m for m in infos if m.startswith("wrote")] == [f"wrote {a}: 2 replacements.", f"wrote {c}: 1 replacements."]
    assert infos[-1] == "3 replacements in 2 files."


def test_write_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A write failure keeps earlier files, leaves the file and its directory intact, stops, and exits 1."""
    a = make(tmp_path, "a.xhtml", "a1")
    b = make(tmp_path, "b.xhtml", "a1")
    c = make(tmp_path, "c.xhtml", "a1")
    real = shutil.copymode

    def copymode(src: Path, dst: Path) -> None:
        if "b.xhtml" in str(src):
            raise PermissionError("denied")
        real(src, dst)

    monkeypatch.setattr(shutil, "copymode", copymode)
    stdin = io.StringIO("y\ny\ny\n")
    monkeypatch.setattr("sys.stdin", stdin)
    run_fail(monkeypatch, 1, [CMD, REGEX, TEMPLATE, str(tmp_path)])
    assert a.read_bytes() == b"X1"
    assert b.read_bytes() == b"a1"
    assert c.read_bytes() == b"a1"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.xhtml", "b.xhtml", "c.xhtml"]
    assert_one_error(caplog, "b.xhtml", "denied")
    assert records(caplog, logging.INFO)[-1] == "1 replacements in 1 files."
    assert capsys.readouterr().out.count("matches") == 2
    assert_clean(capsys, caplog)
