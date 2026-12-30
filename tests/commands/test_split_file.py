# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``split-file``."""

import logging
from pathlib import Path

import pytest
from helpers import locale_table, records, run_fail, run_main

from clet.commands import split_file

MARKER = "<!--clet:file-split-->"
FR_HTML = '<html xml:lang="fr" lang="fr"><body>\n<p>un</p>\n' + MARKER + "\n<p>deux</p>\n</body></html>\n"


def make_source(tmp_path: Path, content: str = FR_HTML, name: str = "file.html") -> Path:
    """Write a source file into ``tmp_path`` and return its path."""
    path = tmp_path / name
    path.write_text(content, encoding="utf-8", newline="")
    return path


def run_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *args: str) -> None:
    """Run split-file on ``tmp_path/file.html`` with output in ``tmp_path``."""
    run_main(monkeypatch, ["split-file", str(tmp_path / "file.html"), "--output-dir", str(tmp_path), *args])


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


def test_default_output_dir_is_cwd(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Without ``--output-dir`` the chapters are written in the current directory, resolved at run time."""
    make_source(tmp_path)
    monkeypatch.chdir(tmp_path)
    run_main(monkeypatch, ["split-file", "file.html"])
    assert_untouched(tmp_path, {"file.html", "chapter-1.xhtml", "chapter-2.xhtml"})


@pytest.mark.parametrize(
    ("argv", "key", "value"),
    [
        (["--start-at", "-1"], "error.invalid-start-at", "-1"),
        (["--filename-format", "chapter.xhtml"], "error.format-missing-n", "chapter.xhtml"),
        (["--ids", "a"], "error.ids-filenames-together", None),
    ],
)
def test_usage_error_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str], key: str, value: str | None
) -> None:
    """Invalid options exit 2 with the usage and the localized message on stderr, nothing on stdout."""
    run_fail(monkeypatch, 2, ["split-file", "file.html", *argv])
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith("usage:")
    message: str = locale_table()[split_file.__name__][key]
    assert (message.format(value=value) if value is not None else message) in err


def test_missing_positional(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A missing positional is a usage error (exit 2)."""
    run_fail(monkeypatch, 2, ["split-file", "--output-dir", str(tmp_path)])
    assert_untouched(tmp_path, set())


def test_extra_positional(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An extra positional is a usage error (exit 2)."""
    make_source(tmp_path)
    run_fail(monkeypatch, 2, ["split-file", str(tmp_path / "file.html"), "other.html", "--output-dir", str(tmp_path)])
    assert_untouched(tmp_path)


@pytest.mark.parametrize("value", ["0", "abc", "1.5"])
def test_invalid_start_at(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str) -> None:
    """A non-positive-integer --start-at is a usage error (exit 2) and writes nothing."""
    make_source(tmp_path)
    run_fail(
        monkeypatch, 2, ["split-file", str(tmp_path / "file.html"), "--output-dir", str(tmp_path), "--start-at", value]
    )
    assert_untouched(tmp_path)


@pytest.mark.parametrize("fmt", ["a/chapter-%n.xhtml", "a\\chapter-%n.xhtml"])
def test_format_separator(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fmt: str) -> None:
    """A path separator in --filename-format is a usage error (exit 2) and writes nothing."""
    make_source(tmp_path)
    run_fail(monkeypatch, 2, ["split-file", str(tmp_path / "file.html"), "--output-dir", str(tmp_path), "-f", fmt])
    assert_untouched(tmp_path)


def test_missing_source(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A missing source file exits 1 and the error names it."""
    run_fail(monkeypatch, 1, ["split-file", str(tmp_path / "nope.html"), "--output-dir", str(tmp_path)])
    assert "nope.html" in caplog.text
    assert_untouched(tmp_path, set())


def test_missing_template(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A missing template file exits 1 and writes nothing."""
    make_source(tmp_path)
    run_fail(
        monkeypatch,
        1,
        ["split-file", str(tmp_path / "file.html"), "-o", str(tmp_path), "-t", str(tmp_path / "t.xhtml")],
    )
    assert_untouched(tmp_path)


def test_invalid_language_with_valid_root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An invalid --language fails even when the root element has a valid language."""
    make_source(tmp_path)
    run_fail(
        monkeypatch, 1, ["split-file", str(tmp_path / "file.html"), "-o", str(tmp_path), "--language", "not a tag!"]
    )
    assert_untouched(tmp_path)


def test_no_language_available(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Without --language or a root attribute the command fails and keeps existing files."""
    make_source(tmp_path, "<p>un</p>\n" + MARKER + "\n<p>deux</p>\n")
    (tmp_path / "chapter-1.xhtml").write_text("old", encoding="utf-8")
    run_ok_fail = [str(tmp_path / "file.html"), "-o", str(tmp_path), "--force"]
    run_fail(monkeypatch, 1, ["split-file", *run_ok_fail])
    assert (tmp_path / "chapter-1.xhtml").read_text(encoding="utf-8") == "old"
    assert_untouched(tmp_path, {"file.html", "chapter-1.xhtml"})


def test_whitespace_only_source(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A whitespace-only source exits 1 and writes nothing."""
    make_source(tmp_path, " \n\t\n")
    run_fail(monkeypatch, 1, ["split-file", str(tmp_path / "file.html"), "-o", str(tmp_path), "-l", "fr"])
    assert_untouched(tmp_path)


def test_consecutive_markers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Consecutive markers exit 1 and write nothing."""
    make_source(tmp_path, f"<p>a</p>\n{MARKER}\n{MARKER}\n<p>b</p>\n")
    run_fail(monkeypatch, 1, ["split-file", str(tmp_path / "file.html"), "-o", str(tmp_path), "-l", "fr"])
    assert_untouched(tmp_path)


def test_number_out_of_range(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A chapter number above 3999 exits 1 and writes nothing."""
    make_source(tmp_path)
    run_fail(monkeypatch, 1, ["split-file", str(tmp_path / "file.html"), "-o", str(tmp_path), "-s", "3999"])
    assert_untouched(tmp_path)


def test_existing_target_without_force(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An existing target without --force exits 1 and nothing changes."""
    make_source(tmp_path)
    (tmp_path / "chapter-2.xhtml").write_text("old", encoding="utf-8")
    run_fail(monkeypatch, 1, ["split-file", str(tmp_path / "file.html"), "-o", str(tmp_path)])
    assert (tmp_path / "chapter-2.xhtml").read_text(encoding="utf-8") == "old"
    assert_untouched(tmp_path, {"file.html", "chapter-2.xhtml"})


@pytest.mark.parametrize("force", [False, True])
def test_source_as_target(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, force: bool) -> None:
    """The source file as a target exits 1 and stays unchanged."""
    make_source(tmp_path, name="chapter-1.xhtml")
    args = [str(tmp_path / "chapter-1.xhtml"), "-o", str(tmp_path), *(["--force"] if force else [])]
    run_fail(monkeypatch, 1, ["split-file", *args])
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
    infos = records(caplog, logging.INFO)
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
    assert len(records(caplog, logging.WARNING)) == 1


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
    ("code", "extra"),
    [
        (2, ["--ids", "a", "b"]),
        (2, ["--filenames", "x.xhtml"]),
        (2, ["--ids", "a", "b", "--filenames", "x.xhtml"]),
        (2, ["--ids", "a", "--filenames", "dir/x.xhtml"]),
        (1, ["--ids", "a", "nope", "--filenames", "x.xhtml", "y.xhtml"]),
    ],
)
def test_ids_invalid_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, code: int, extra: list[str]
) -> None:
    """Missing partner option, length mismatch or separator is a usage error (exit 2); an unknown id exits 1.

    Nothing is written in any case.
    """
    make_source(tmp_path, IDS_HTML)
    run_fail(monkeypatch, code, ["split-file", str(tmp_path / "file.html"), "--output-dir", str(tmp_path), *extra])
    assert_untouched(tmp_path)
