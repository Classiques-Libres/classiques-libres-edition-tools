# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``create-draft``."""

import json
from argparse import ArgumentParser
from collections.abc import Callable
from pathlib import Path

import pytest
from helpers import locale_table, run_fail, run_main
from lxml import etree

from clet.commands import create_draft as cd
from clet.commands.clet_command import CMD_REGISTRY
from clet.lib.importers import http_client


def test_ok(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """Test OK when all required arguments are provided."""
    run_main(
        monkeypatch,
        ["create-draft", "--author", "Victor Hugo", "--title", "Les Misérables", "--language", "fr",
         "--output-dir", str(tmp_path)],
    )  # fmt: skip
    out, err = capsys.readouterr()
    assert out.startswith("INFO - ")  # Messages go through the logger, whose console handler writes to stdout
    assert err.strip() == ""


def test_default_output_dir_is_cwd(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Without ``--output-dir`` the project is created in the current directory, resolved at run time."""
    monkeypatch.chdir(tmp_path)
    run_main(monkeypatch, ["create-draft", "--author", "Victor Hugo", "--title", "Les Misérables", "--language", "fr"])
    assert [p.name for p in tmp_path.iterdir()] == ["victor-hugo_les-miserables"]


def test_empty_author(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI subcommand returns an error when no author is provided."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, ["create-draft", "--author"])
    out, err = capsys.readouterr()
    assert out.strip() == ""
    assert err.strip().startswith("usage:")
    assert "clet create-draft [-h]" in err.strip()
    assert e.type is SystemExit
    assert e.value.code == 2


def test_long_author(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI subcommand returns an error when the author is too long."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, ["create-draft", "--author", "x" * 201])
    out, err = capsys.readouterr()
    assert out.strip() == ""
    assert err.strip().startswith("usage:")
    assert "clet create-draft [-h]" in err.strip()
    assert e.type is SystemExit
    assert e.value.code == 2


def _parse(*args: str):
    """Parse ``args`` with the command's own parser."""
    parser = ArgumentParser(prog="clet create-draft", add_help=False)
    cd.CreateDraft().build_parser(parser)
    return parser.parse_args(list(args))


def test_all_options_wired(tmp_path: Path) -> None:
    """Every create-draft option is accepted and reaches the namespace."""
    ns = _parse(
        "--author", "A", "--author", "B", "--title", "T", "--translator", "Tr", "--illustrator", "Il",
        "--email", "a@b.c", "--language", "fr", "--source-url", "https://x", "--license", "cc0",
        "--output-dir", str(tmp_path), "--force",
    )  # fmt: skip
    assert (ns.author, ns.title, ns.translator, ns.illustrator) == (["A", "B"], "T", "Tr", "Il")
    assert (ns.email, ns.language, ns.source_url, ns.license) == ("a@b.c", "fr", "https://x", "cc0")
    assert ns.output_dir == tmp_path
    assert ns.force is True


def test_bounds(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """Authors: 10 accepted, 11 a usage error (exit 2); title 300 / language 35 limits."""
    ten = [x for i in range(10) for x in ("--author", f"a{i}")]
    cd.CreateDraft().validate_arguments(_parse(*ten, "--title", "T", "--language", "fr"))
    run_fail(monkeypatch, 2, ["create-draft", *ten, "--author", "a10", "--title", "T", "--output-dir", str(tmp_path)])
    assert locale_table()[cd.__name__]["error.author-count"].format(count=11) in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
    assert _parse("--author", "x" * 200).author == ["x" * 200]
    assert _parse("--title", "x" * 300).title == "x" * 300
    for opt, n in (("--author", 201), ("--title", 301), ("--translator", 201)):
        with pytest.raises(SystemExit):
            _parse(opt, "x" * n)


def test_help_and_registry(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """``-h`` exits 0 and prints the description; the command is registered as create-draft."""
    assert CMD_REGISTRY["create-draft"] is cd.CreateDraft
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, ["create-draft", "-h"])
    assert e.value.code == 0
    assert locale_table()[cd.__name__]["description.short"] in capsys.readouterr().out


def _project(base: Path) -> Path:
    """Return the single project directory created under ``base``."""
    (project,) = (p for p in base.iterdir() if not p.name.startswith("."))
    return project


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_offline_end_to_end(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lang: str) -> None:
    """A full offline run builds well-formed XML even when the title contains ``&``."""
    run_main(monkeypatch, ["create-draft", "--author", "Jean Dupont", "--title", "Tom & Jerry", "--language", lang,
                           "--output-dir", str(tmp_path)])  # fmt: skip
    project = _project(tmp_path)
    assert project.name == "jean-dupont_tom-jerry"
    assert (project / "src" / "mimetype").is_file()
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
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    source: str,
    fetch: Callable[[str], bytes],
    extra: list[str],
    name: str,
) -> None:
    """Imports run through the command with an injected fetch, never the network."""
    monkeypatch.setattr(http_client, "fetch", fetch)
    run_main(
        monkeypatch, ["create-draft", *extra, "--language", "fr", "--source-url", source, "--output-dir", str(tmp_path)]
    )
    project = _project(tmp_path)
    assert project.name == name
    body = (project / "src" / "epub" / "text" / "body.xhtml").read_text(encoding="utf-8")
    assert "Il était une fois" in body or "Bonjour le monde" in body
