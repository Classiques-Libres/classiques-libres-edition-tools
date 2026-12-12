# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``create-draft``."""

import sys

import pytest

from clet import cli


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``cli.main()`` for sub-command with the given command-line arguments."""
    monkeypatch.setattr(sys, "argv", ["clet", "create-draft", *args])
    cli.main()


def test_ok(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test OK when all required arguments are provided."""
    run_main(monkeypatch, "--author", "Victor Hugo", "--title", "Les Misérables", "--language", "fr")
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
