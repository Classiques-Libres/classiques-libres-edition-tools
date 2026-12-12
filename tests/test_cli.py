# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the Command Line interface (clet) of the Classiques Libres Toolbox."""

import contextlib
import logging
import sys

import pytest

from clet import cli


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``cli.main()`` with the given command-line arguments."""
    monkeypatch.setattr(sys, "argv", ["clet", *args])
    cli.main()


def test_cli_version(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI version command returns the correct version string."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "-V")
    out, err = capsys.readouterr()
    assert out.strip().startswith("Classiques Libres Edition Tools CLI")
    assert err.strip() == ""
    assert e.type is SystemExit
    assert e.value.code == 0


def test_cli_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI help command returns the correct help string."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "-h")
    out, err = capsys.readouterr()
    assert out.strip().startswith("usage:")
    assert "clet [-h] [-V] [-v | -q]" in out.strip()
    assert err.strip() == ""
    assert e.type is SystemExit
    assert e.value.code == 0


def test_call_subcommand(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI subcommand call works correctly."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "create-draft", "-h")
    out, err = capsys.readouterr()
    assert out.strip().startswith("usage:")
    assert "clet create-draft [-h]" in out.strip()
    assert err.strip() == ""
    assert e.type is SystemExit
    assert e.value.code == 0


def test_cli_invalid_flag(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI help command returns the correct help string."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, "-x")
    out, err = capsys.readouterr()
    assert out.strip() == ""
    assert err.strip().startswith("usage:")
    assert "clet [-h] [-V] [-v | -q]" in err.strip()
    assert e.type is SystemExit
    assert e.value.code == 2


@pytest.mark.parametrize(
    "flag, level",
    [("-v", logging.DEBUG), ("create-draft", logging.INFO), ("-q", logging.WARNING)],
    ids=["verbose", "default", "quiet"],
)
def test_log_level(monkeypatch: pytest.MonkeyPatch, flag: str, level: int) -> None:
    """Test that the CLI `-v` and `-q` flags works correctly."""
    with contextlib.suppress(SystemExit):  # create-draft fails on missing options; the level is set before
        run_main(monkeypatch, flag)
    assert logging.getLogger().level == level
