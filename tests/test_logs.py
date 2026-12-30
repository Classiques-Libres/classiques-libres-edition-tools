# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the logging configuration of the Classiques Libres Toolbox."""

import logging
from pathlib import Path

import pytest

from clet.logs import configure_console_logging, configure_file_logging


def test_console_logging_with_existing_handlers(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    """Console logging writes INFO to stdout and keeps the handlers already on the root logger."""
    root = logging.getLogger()
    before = list(root.handlers)
    configure_console_logging()
    assert all(h in root.handlers for h in before)
    assert root.level == logging.INFO
    logging.getLogger("clet.test").info("hello")
    assert "INFO - hello" in capsys.readouterr().out
    assert "hello" in caplog.text


def test_add_log_file_writes_records(tmp_path: Path) -> None:
    """Records logged after `add_log_file` are appended to the file with a timestamp."""
    log_file = tmp_path / "clet.log"
    configure_file_logging(log_file)
    logging.getLogger().setLevel(logging.INFO)
    logging.getLogger("clet.test").info("hello")
    for handler in logging.getLogger().handlers:
        handler.flush()
    content = log_file.read_text(encoding="utf-8")
    assert "INFO - hello" in content
    assert content[:4].isdigit()  # asctime starts with the year


def test_add_log_file_appends(tmp_path: Path) -> None:
    """An existing log file is appended to, not overwritten."""
    log_file = tmp_path / "clet.log"
    log_file.write_text("previous\n", encoding="utf-8")
    configure_file_logging(log_file)
    logging.getLogger().setLevel(logging.INFO)
    logging.getLogger("clet.test").info("next")
    for handler in logging.getLogger().handlers:
        handler.flush()
    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "previous"
    assert "next" in lines[1]


def test_add_log_file_bad_path(tmp_path: Path) -> None:
    """An unopenable path raises `OSError`."""
    with pytest.raises(OSError):
        configure_file_logging(tmp_path / "missing-dir" / "clet.log")
