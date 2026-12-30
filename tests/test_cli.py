# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the Command Line interface (clet) of the Classiques Libres Toolbox."""

import contextlib
import logging
from pathlib import Path

import pytest
from helpers import locale_table, run_main

from clet import i18n


def test_cli_version(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI version command returns the correct version string."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, ["-V"])
    out, err = capsys.readouterr()
    assert out.strip().startswith("Classiques Libres Edition Tools CLI")
    assert err.strip() == ""
    assert e.type is SystemExit
    assert e.value.code == 0


def test_cli_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI help command returns the correct help string."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, ["-h"])
    out, err = capsys.readouterr()
    assert out.strip().startswith("usage:")
    assert "clet [-h] [-V] [-v | -q]" in out.strip()
    assert err.strip() == ""
    assert e.type is SystemExit
    assert e.value.code == 0


def test_call_subcommand(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI subcommand call works correctly."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, ["create-draft", "-h"])
    out, err = capsys.readouterr()
    assert out.strip().startswith("usage:")
    assert "clet create-draft [-h]" in out.strip()
    assert err.strip() == ""
    assert e.type is SystemExit
    assert e.value.code == 0


def test_cli_invalid_flag(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that the CLI help command returns the correct help string."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, ["-x"])
    out, err = capsys.readouterr()
    assert out.strip() == ""
    assert err.strip().startswith("usage:")
    assert "clet [-h] [-V] [-v | -q]" in err.strip()
    assert e.type is SystemExit
    assert e.value.code == 2


def test_log_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Test that `--log-file` writes the logs of the run to the file."""
    log_file = tmp_path / "clet.log"
    with contextlib.suppress(SystemExit):  # No command: prints help and exits or returns
        run_main(monkeypatch, ["-v", "--log-file", str(log_file)])
    for handler in logging.getLogger().handlers:
        handler.flush()
    assert "No Command called" in log_file.read_text(encoding="utf-8")


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_log_file_bad_path(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, lang: str
) -> None:
    """Test that an unwritable `--log-file` is a usage error (exit 2) worded in the user's locale."""
    monkeypatch.setattr(i18n, "system_language", lambda: lang)
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, ["--log-file", str(tmp_path / "missing-dir" / "clet.log")])
    assert e.value.code == 2
    template: str = locale_table(lang)["clet.cli"]["log-file.error"]
    prefix, suffix = template.split("{error}")
    err = capsys.readouterr().err
    assert prefix in err
    assert "clet.log" in err
    assert suffix in err


@pytest.mark.parametrize(
    "flag, level",
    [("-v", logging.DEBUG), ("", logging.INFO), ("-q", logging.WARNING)],
    ids=["verbose", "default", "quiet"],
)
def test_log_level(monkeypatch: pytest.MonkeyPatch, flag: str, level: int) -> None:
    """Test that the CLI `-v` and `-q` flags works correctly."""
    with contextlib.suppress(SystemExit):  # Help (-h or no args) exits; the level is set before
        run_main(monkeypatch, [flag])
    assert logging.getLogger().level == level
