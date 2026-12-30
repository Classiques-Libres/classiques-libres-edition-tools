# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Shared pytest fixtures: state isolation and factories for the test suite."""

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from clet import i18n


@pytest.fixture(autouse=True)
def pin_language(monkeypatch: pytest.MonkeyPatch) -> None:
    """Translate CLI messages in English, whatever the system locale."""
    monkeypatch.setattr(i18n, "system_language", lambda: i18n.DEFAULT_LOCALE)


@pytest.fixture(autouse=True)
def isolate_root_logger() -> Iterator[logging.Logger]:
    """Restore the root logger level and close the handlers ``cli.main()`` adds (console, ``--log-file``)."""
    root = logging.getLogger()
    saved_level = root.level
    saved_handlers = list(root.handlers)
    yield root
    root.setLevel(saved_level)
    for handler in list(root.handlers):
        # pytest swaps its own capture handlers between test phases; leave them to pytest.
        if handler not in saved_handlers and not type(handler).__module__.startswith("_pytest"):
            root.removeHandler(handler)
            handler.close()


@pytest.fixture(scope="session")
def project_root() -> Path:
    """Return the directory that holds pyproject.toml."""
    return Path(__file__).resolve().parent.parent
