# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Shared pytest fixtures: state isolation and factories for the test suite."""

import locale
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

# Module-level ``Ì18n`` objects fix their language at import time, so pin the locale to English for the test suite.
_real_getlocale = locale.getlocale
locale.getlocale = lambda *args: ("en_GB", "UTF-8")  # pyright: ignore[reportUnknownLambdaType]  # ty: ignore[invalid-assignment]
try:
    import clet.cli  # pyright: ignore[reportUnusedImport]  # noqa: F401
    from clet.commands import *  # noqa: F403
finally:
    locale.getlocale = _real_getlocale


@pytest.fixture(autouse=True)
def isolate_root_logger() -> Iterator[logging.Logger]:
    """Restore the root logger level and non-pytest handlers after the test."""
    root = logging.getLogger()
    saved_level = root.level
    saved_handlers = list(root.handlers)
    yield root
    root.setLevel(saved_level)
    for handler in list(root.handlers):
        if handler not in saved_handlers and not (type(handler).__module__.startswith("_pytest")):
            root.removeHandler(handler)
    for handler in saved_handlers:
        if handler not in root.handlers and not (type(handler).__module__.startswith("_pytest")):
            root.addHandler(handler)


@pytest.fixture(scope="session")
def project_root() -> Path:
    """Return the directory that holds pyproject.toml."""
    return Path(__file__).resolve().parent.parent
