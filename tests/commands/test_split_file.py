# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``split-file``."""

import logging
import sys
from pathlib import Path

import pytest

from clet import cli

MARKER = "<!--clet:file-split-->"
FR_HTML = '<html xml:lang="fr" lang="fr"><body>\n<p>un</p>\n' + MARKER + "\n<p>deux</p>\n</body></html>\n"


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``cli.main()`` for sub-command with the given command-line arguments."""
    monkeypatch.setattr(sys, "argv", ["clet", "split-file", *args])
    cli.main()


def make_source(tmp_path: Path, content: str = FR_HTML, name: str = "file.html") -> Path:
    """Write a source file into ``tmp_path`` and return its path."""
    path = tmp_path / name
    path.write_text(content, encoding="utf-8", newline="")
    return path


def run_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *args: str) -> None:
    """Run split-file on ``tmp_path/file.html`` with output in ``tmp_path``."""
    run_main(monkeypatch, str(tmp_path / "file.html"), "--output-dir", str(tmp_path), *args)


def run_fail(monkeypatch: pytest.MonkeyPatch, code: int, *args: str) -> None:
    """Run split-file and assert it exits with ``code``."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, *args)
    assert e.value.code == code


def assert_untouched(tmp_path: Path, expected: set[str] | None = None) -> None:
    """Assert ``tmp_path`` holds only ``expected`` entries (default: the source) and no ``.clet-*`` directory."""
    names = {p.name for p in tmp_path.iterdir()}
    assert names == (expected if expected is not None else {"file.html"})
    assert not list(tmp_path.glob(".clet-*"))


def test_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test OK when all required arguments are provided."""
    make_source(tmp_path)
    run_ok(monkeypatch, tmp_path)
    assert (tmp_path / "chapter-1.xhtml").is_file()
    assert (tmp_path / "chapter-2.xhtml").is_file()


def test_negative_start_at(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI subcommand returns an error when --start-at is negative."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "file.html", "--start-at", "-1")
    out, err = capsys.readouterr()
    assert out.strip() == ""
    assert err.strip() == ""  # Output is empty because it sent too logger (and from there to stdout)
    assert e.type is SystemExit
    assert e.value.code == 1


def test_format_missing_n(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI subcommand returns an error when --filename-format is missing %n."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "file.html", "--filename-format", "chapter.xhtml")
    out, err = capsys.readouterr()
    assert out.strip() == ""
    assert err.strip() == ""  # Output is empty because it sent too logger (and from there to stdout)
    assert e.type is SystemExit
    assert e.value.code == 1


def test_missing_positional(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A missing positional is a usage error (exit 2)."""
    run_fail(monkeypatch, 2, "--output-dir", str(tmp_path))
    assert_untouched(tmp_path, set())


def test_extra_positional(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An extra positional is a usage error (exit 2)."""
    make_source(tmp_path)
    run_fail(monkeypatch, 2, str(tmp_path / "file.html"), "other.html", "--output-dir", str(tmp_path))
    assert_untouched(tmp_path)


@pytest.mark.parametrize("value", ["0", "abc", "1.5"])
def test_invalid_start_at(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str) -> None:
    """A non-positive-integer --start-at exits 1 and writes nothing."""
    make_source(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path / "file.html"), "--output-dir", str(tmp_path), "--start-at", value)
    assert_untouched(tmp_path)


@pytest.mark.parametrize("fmt", ["a/chapter-%n.xhtml", "a\\chapter-%n.xhtml"])
def test_format_separator(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fmt: str) -> None:
    """A path separator in --filename-format exits 1 and writes nothing."""
    make_source(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path / "file.html"), "--output-dir", str(tmp_path), "-f", fmt)
    assert_untouched(tmp_path)


def test_missing_source(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A missing source file exits 1 and the error names it."""
    run_fail(monkeypatch, 1, str(tmp_path / "nope.html"), "--output-dir", str(tmp_path))
    assert "nope.html" in caplog.text
    assert_untouched(tmp_path, set())


def test_missing_template(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A missing template file exits 1 and writes nothing."""
    make_source(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path / "file.html"), "-o", str(tmp_path), "-t", str(tmp_path / "t.xhtml"))
    assert_untouched(tmp_path)


def test_invalid_language_with_valid_root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An invalid --language fails even when the root element has a valid language."""
    make_source(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path / "file.html"), "-o", str(tmp_path), "--language", "not a tag!")
    assert_untouched(tmp_path)


def test_no_language_available(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Without --language or a root attribute the command fails and keeps existing files."""
    make_source(tmp_path, "<p>un</p>\n" + MARKER + "\n<p>deux</p>\n")
    (tmp_path / "chapter-1.xhtml").write_text("old", encoding="utf-8")
    run_ok_fail = [str(tmp_path / "file.html"), "-o", str(tmp_path), "--force"]
    run_fail(monkeypatch, 1, *run_ok_fail)
    assert (tmp_path / "chapter-1.xhtml").read_text(encoding="utf-8") == "old"
    assert_untouched(tmp_path, {"file.html", "chapter-1.xhtml"})


def test_whitespace_only_source(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A whitespace-only source exits 1 and writes nothing."""
    make_source(tmp_path, " \n\t\n")
    run_fail(monkeypatch, 1, str(tmp_path / "file.html"), "-o", str(tmp_path), "-l", "fr")
    assert_untouched(tmp_path)


def test_consecutive_markers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Consecutive markers exit 1 and write nothing."""
    make_source(tmp_path, f"<p>a</p>\n{MARKER}\n{MARKER}\n<p>b</p>\n")
    run_fail(monkeypatch, 1, str(tmp_path / "file.html"), "-o", str(tmp_path), "-l", "fr")
    assert_untouched(tmp_path)


def test_number_out_of_range(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A chapter number above 3999 exits 1 and writes nothing."""
    make_source(tmp_path)
    run_fail(monkeypatch, 1, str(tmp_path / "file.html"), "-o", str(tmp_path), "-s", "3999")
    assert_untouched(tmp_path)


def test_existing_target_without_force(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An existing target without --force exits 1 and nothing changes."""
    make_source(tmp_path)
    (tmp_path / "chapter-2.xhtml").write_text("old", encoding="utf-8")
    run_fail(monkeypatch, 1, str(tmp_path / "file.html"), "-o", str(tmp_path))
    assert (tmp_path / "chapter-2.xhtml").read_text(encoding="utf-8") == "old"
    assert_untouched(tmp_path, {"file.html", "chapter-2.xhtml"})


@pytest.mark.parametrize("force", [False, True])
def test_source_as_target(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, force: bool) -> None:
    """The source file as a target exits 1 and stays unchanged."""
    make_source(tmp_path, name="chapter-1.xhtml")
    args = [str(tmp_path / "chapter-1.xhtml"), "-o", str(tmp_path), *(["--force"] if force else [])]
    run_fail(monkeypatch, 1, *args)
    assert (tmp_path / "chapter-1.xhtml").read_text(encoding="utf-8") == FR_HTML
    assert_untouched(tmp_path, {"chapter-1.xhtml"})


def test_language_option(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """--language is used verbatim, even over the root attribute."""
    make_source(tmp_path)
    run_ok(monkeypatch, tmp_path, "--language", "en-GB")
    assert 'xml:lang="en-GB"' in (tmp_path / "chapter-1.xhtml").read_text(encoding="utf-8")


def test_language_from_root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The language comes from the source root element when --language is omitted."""
    make_source(tmp_path)
    run_ok(monkeypatch, tmp_path)
    assert 'xml:lang="fr"' in (tmp_path / "chapter-2.xhtml").read_text(encoding="utf-8")


def test_force_overwrites(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """--force replaces an existing target and leaves no staging directory."""
    make_source(tmp_path)
    (tmp_path / "chapter-1.xhtml").write_text("old", encoding="utf-8")
    run_ok(monkeypatch, tmp_path, "--force")
    assert "<p>un</p>" in (tmp_path / "chapter-1.xhtml").read_text(encoding="utf-8")
    assert_untouched(tmp_path, {"file.html", "chapter-1.xhtml", "chapter-2.xhtml"})


def test_info_line_per_file_in_order(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """One info line per written file, in chapter order."""
    make_source(tmp_path)
    caplog.set_level(logging.INFO)
    run_ok(monkeypatch, tmp_path)
    infos = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert len(infos) == 2
    assert "chapter-1.xhtml" in infos[0]
    assert "chapter-2.xhtml" in infos[1]


def test_no_marker_one_file_one_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A source without marker gives one file and one warning."""
    make_source(tmp_path, '<html lang="fr"><body><p>un</p></body></html>')
    caplog.set_level(logging.INFO)
    run_ok(monkeypatch, tmp_path)
    assert (tmp_path / "chapter-1.xhtml").is_file()
    assert not (tmp_path / "chapter-2.xhtml").exists()
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


IDS_HTML = (
    '<html xml:lang="fr" lang="fr"><body>\n<section id="a"><p>un</p></section>\n'
    '<section id="b"><p>deux</p></section>\n</body></html>\n'
)


def test_ids_and_filenames(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Splitting at ids writes the named files with the matching content."""
    make_source(tmp_path, IDS_HTML)
    run_ok(monkeypatch, tmp_path, "--ids", "a", "b", "--filenames", "intro.xhtml", "main.xhtml")
    first = (tmp_path / "intro.xhtml").read_text(encoding="utf-8")
    second = (tmp_path / "main.xhtml").read_text(encoding="utf-8")
    assert "<p>un</p>" in first
    assert "<p>deux</p>" in second
    assert "<p>un</p>" not in second
    assert not (tmp_path / "chapter-1.xhtml").exists()


@pytest.mark.parametrize(
    "extra",
    [
        ["--ids", "a", "b"],
        ["--filenames", "x.xhtml"],
        ["--ids", "a", "b", "--filenames", "x.xhtml"],
        ["--ids", "a", "--filenames", "dir/x.xhtml"],
        ["--ids", "a", "nope", "--filenames", "x.xhtml", "y.xhtml"],
    ],
)
def test_ids_invalid_writes_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, extra: list[str]) -> None:
    """Missing partner option, length mismatch, separator or unknown id exits 1 and writes nothing."""
    make_source(tmp_path, IDS_HTML)
    run_fail(monkeypatch, 1, str(tmp_path / "file.html"), "--output-dir", str(tmp_path), *extra)
    assert_untouched(tmp_path)
