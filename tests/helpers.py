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


def make_project(
    root: Path, files: dict[str, str | bytes], *, language: str = "fr", spine: list[str] | None = None
) -> Path:
    """Write a minimal ebook project under ``root`` and return ``root``.

    Writes ``src/META-INF/container.xml`` (rootfile ``epub/content.opf``), the package file (``dc:language``,
    ``dc:title``, an empty manifest and a spine with one ``itemref`` per ``spine`` idref) and ``files`` (relative path
    to content) under ``src/epub``.
    """
    (root / "src" / "META-INF").mkdir(parents=True, exist_ok=True)
    (root / "src" / "epub").mkdir(parents=True, exist_ok=True)
    make(root / "src" / "META-INF", "container.xml", _CONTAINER)
    itemrefs = "".join(f'<itemref idref="{idref}"/>' for idref in spine or [])
    make(
        root / "src" / "epub",
        "content.opf",
        f'<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:language>{language}</dc:language>'
        f"<dc:title>Titre</dc:title></metadata><manifest/><spine>{itemrefs}</spine></package>\n",
    )
    for name, content in files.items():
        path = root / "src" / "epub" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        make(path.parent, path.name, content)
    return root


_CONTAINER = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles>'
    '<rootfile full-path="epub/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>\n'
)


def xhtml_doc(body: str) -> str:
    """Wrap a body fragment in a minimal XHTML document (no declaration, no whitespace)."""
    return f'<html xmlns="http://www.w3.org/1999/xhtml"><body>{body}</body></html>'
