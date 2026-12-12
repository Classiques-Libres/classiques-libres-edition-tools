# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``split-file``."""

import sys

import pytest

from clet import cli


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``cli.main()`` for sub-command with the given command-line arguments."""
    monkeypatch.setattr(sys, "argv", ["clet", "split-file", *args])
    cli.main()


def test_ok(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test OK when all required arguments are provided."""
    run_main(monkeypatch, "file.html")
    out, err = capsys.readouterr()
    assert out.strip() == ""  # Output is empty because it sent too logger (and from there to stdout)
    assert err.strip() == ""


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
