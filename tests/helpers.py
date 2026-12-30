# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Shared test helpers: run the CLI, write and snapshot files, read captured log records.

Plain functions: the pytest fixtures they need (``monkeypatch``, ``caplog``, ``tmp_path``) are passed in.
Importable as ``helpers`` because pytest puts ``tests/`` (the ``conftest.py`` directory) on ``sys.path``.
"""

import json
import logging
import sys
from importlib import resources
from pathlib import Path
from typing import Any

import pytest

from clet import cli


def locale_table(lang: str = "en") -> dict[str, Any]:
    """Read ``src/clet/locales/<lang>.json`` straight from the package, bypassing ``clet.i18n``."""
    return json.loads(resources.files("clet.locales").joinpath(f"{lang}.json").read_text(encoding="utf-8"))


def run_main(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> None:
    """Run ``cli.main()`` with ``argv``, the command line after ``clet`` (e.g. ``["clean", "a.xhtml"]``)."""
    monkeypatch.setattr(sys, "argv", ["clet", *argv])
    cli.main()


def run_fail(monkeypatch: pytest.MonkeyPatch, code: int, argv: list[str]) -> None:
    """Run ``cli.main()`` with ``argv`` (see `run_main`) and assert it exits with ``code``."""
    with pytest.raises(SystemExit) as e:
        run_main(monkeypatch, argv)
    assert e.value.code == code


def make(directory: Path, name: str, content: str | bytes) -> Path:
    """Write ``content`` to ``directory/name`` without newline translation and return its path."""
    path = directory / name
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def snapshot(root: Path) -> dict[str, bytes]:
    """Return the bytes of every file under ``root``, keyed by relative path."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def records(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    """Return the messages logged at exactly ``level``."""
    return [r.getMessage() for r in caplog.records if r.levelno == level]


def assert_one_error(caplog: pytest.LogCaptureFixture, *names: str) -> None:
    """Assert exactly one error record, naming every one of ``names``."""
    errors = records(caplog, logging.ERROR)
    assert len(errors) == 1
    for name in names:
        assert name in errors[0]


def xhtml_doc(body: str) -> str:
    """Wrap a body fragment in a minimal XHTML document (no declaration, no whitespace)."""
    return f'<html xmlns="http://www.w3.org/1999/xhtml"><body>{body}</body></html>'
