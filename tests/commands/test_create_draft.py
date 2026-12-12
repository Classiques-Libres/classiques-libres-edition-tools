# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``create-draft``."""

import ast
import json
import sys
from argparse import ArgumentParser
from functools import partial
from pathlib import Path

import pytest
from lxml import etree

from clet import cli
from clet.commands import create_draft as cd
from clet.commands.clet_command import CMD_REGISTRY
from clet.lib.draft_builder import build_draft
from clet.lib.importer import Fetch


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``cli.main()`` for sub-command with the given command-line arguments."""
    monkeypatch.setattr(sys, "argv", ["clet", "create-draft", *args])
    cli.main()


def test_ok(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """Test OK when all required arguments are provided."""
    run_main(
        monkeypatch,
        "--author",
        "Victor Hugo",
        "--title",
        "Les Misérables",
        "--language",
        "fr",
        "--output-dir",
        str(tmp_path),
    )
    out, err = capsys.readouterr()
    assert out.strip() == ""  # Output is empty because it sent too logger (and from there to stdout)
    assert err.strip() == ""


def test_empty_author(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI subcommand returns an error when no author is provided."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--author")
    out, err = capsys.readouterr()
    assert out.strip() == ""
    assert err.strip().startswith("usage:")
    assert "clet create-draft [-h]" in err.strip()
    assert e.type is SystemExit
    assert e.value.code == 2


def test_long_author(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI subcommand returns an error when the author is too long."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "--author", "x" * 201)
    out, err = capsys.readouterr()
    assert out.strip() == ""
    assert err.strip().startswith("usage:")
    assert "clet create-draft [-h]" in err.strip()
    assert e.type is SystemExit
    assert e.value.code == 2


def _parse(*args: str):
    """Parse ``args`` with the command's own parser."""
    parser = cd.CreateDraft().build_parser(ArgumentParser(prog="clet create-draft", add_help=False))
    return parser.parse_args(list(args))


def test_all_options_wired(tmp_path: Path) -> None:
    """Every option of Requirement 1.1 is accepted and reaches the namespace."""
    ns = _parse(
        "--author", "A", "--author", "B", "--title", "T", "--translator", "Tr", "--illustrator", "Il",
        "--email", "a@b.c", "--language", "fr", "--source-url", "https://x", "--license", "cc0",
        "--output-dir", str(tmp_path), "--force",
    )  # fmt: skip
    assert (ns.author, ns.title, ns.translator, ns.illustrator) == (["A", "B"], "T", "Tr", "Il")
    assert (ns.email, ns.language, ns.source_url, ns.license) == ("a@b.c", "fr", "https://x", "cc0")
    assert ns.output_dir == tmp_path
    assert ns.force is True


def test_bounds() -> None:
    """Authors: 10 accepted, 11 rejected; title 300 / language 35 limits."""
    ten = [x for i in range(10) for x in ("--author", f"a{i}")]
    cd.CreateDraft().validate_arguments(_parse(*ten, "--title", "T", "--language", "fr"))
    with pytest.raises(SystemExit), cd.exit_on_error(cd._logger):  # pyright: ignore[reportPrivateUsage]
        cd.CreateDraft().validate_arguments(_parse(*ten, "--author", "a10", "--title", "T", "--language", "fr"))
    assert _parse("--title", "x" * 300).title == "x" * 300
    assert _parse("--language", "x" * 35).language == "x" * 35
    for opt, n in (("--author", 201), ("--title", 301), ("--language", 36), ("--translator", 201)):
        with pytest.raises(SystemExit):
            _parse(opt, "x" * n)


def test_help_and_registry(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """``-h`` exits 0 and prints the description; the command is registered as create-draft."""
    assert CMD_REGISTRY["create-draft"] is cd.CreateDraft
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "-h")
    assert e.value.code == 0
    assert cd._("description.short") in capsys.readouterr().out  # pyright: ignore[reportPrivateUsage]


def test_no_print(project_root: Path) -> None:
    """The command reports through the logger only (Req 7.3)."""
    tree = ast.parse((project_root / "src" / "clet" / "commands" / "create_draft.py").read_text(encoding="utf-8"))
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "print"]


def _project(base: Path) -> Path:
    """Return the single project directory created under ``base``."""
    (project,) = (p for p in base.iterdir() if not p.name.startswith("."))
    return project


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_offline_end_to_end(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lang: str) -> None:
    """A full offline run builds well-formed XML even when the title contains ``&``."""
    run_main(monkeypatch, "--author", "Jean Dupont", "--title", "Tom & Jerry", "--language", lang,
             "--output-dir", str(tmp_path))  # fmt: skip
    project = _project(tmp_path)
    assert project.name == "jean-dupont_tom-jerry"
    assert (project / "mimetype").is_file()
    for f in (project / "src").rglob("*"):
        if f.suffix in {".xhtml", ".opf", ".xml"}:
            etree.parse(f)  # raises if malformed
    opf = (project / "src" / "epub" / "content.opf").read_text(encoding="utf-8")
    assert "Tom &amp; Jerry" in opf


def _gutenberg_fetch(url: str) -> bytes:
    """Fake Gutenberg cache."""
    assert url.startswith("https://www.gutenberg.org/cache/epub/7/")
    return (
        "<html><body><pre>Title: Candide\nAuthor: Voltaire</pre>\n<p>*** START OF THE PROJECT GUTENBERG EBOOK ***</p>\n"
        "<p>Il était une fois.</p>\n<p>*** END OF THE PROJECT GUTENBERG EBOOK ***</p></body></html>"
    ).encode()


def _wikisource_fetch(url: str) -> bytes:
    """Fake MediaWiki API."""
    assert url.startswith("https://fr.wikisource.org/w/api.php")
    return json.dumps({"parse": {"text": "<div><p>Bonjour le monde</p></div>"}}).encode()


@pytest.mark.parametrize(
    ("source", "fetch", "extra", "name"),
    [
        ("https://www.gutenberg.org/ebooks/7", _gutenberg_fetch, [], "voltaire_candide"),
        ("https://fr.wikisource.org/wiki/X", _wikisource_fetch, ["--author", "Ano", "--title", "X"], "ano_x"),
    ],
    ids=["gutenberg", "wikisource"],
)
def test_import_end_to_end_fake_fetch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source: str, fetch: Fetch, extra: list[str], name: str
) -> None:
    """Imports run through the command with an injected fetch, never the network."""
    monkeypatch.setattr(cd, "build_draft", partial(build_draft, fetch=fetch))
    run_main(monkeypatch, *extra, "--language", "fr", "--source-url", source, "--output-dir", str(tmp_path))
    project = _project(tmp_path)
    assert project.name == name
    body = (project / "src" / "epub" / "text" / "body.xhtml").read_text(encoding="utf-8")
    assert "Il était une fois" in body or "Bonjour le monde" in body
