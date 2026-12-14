# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the importer registry."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest

from clet.errors import UnsupportedSourceError
from clet.lib import importers
from clet.lib.importers import importer_registry
from clet.lib.importers.importer_registry import (
    SourceCapabilities,
    classify_source,
    import_source,
    normalize_url,
    register_importer,
)

if TYPE_CHECKING:
    from pathlib import Path


def _no_fetch(url: str) -> bytes:
    """Fail the test if called."""
    raise AssertionError(url)


@pytest.mark.parametrize(
    ("url", "kind", "expected"),
    [
        ("https://www.gutenberg.org/ebooks/1234", "gutenberg", "https://www.gutenberg.org/ebooks/1234"),
        (
            "http://gutenberg.org/files/42/42-h/42-h.htm",
            "gutenberg",
            "https://gutenberg.org/files/42/42-h/42-h.htm",
        ),
        ("https://fr.wikisource.org/wiki/Candide", "wikisource", "https://fr.wikisource.org/wiki/Candide"),
        (
            "http://wikisource.org/w/index.php?title=Foo",
            "wikisource",
            "https://wikisource.org/w/index.php?title=Foo",
        ),
    ],
)
def test_classify_accepts(url: str, kind: str, expected: str) -> None:
    """Supported URLs are classified and upgraded to https."""
    assert classify_source(url) == (kind, expected)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://www.gutenberg.org/ebooks/1",
        "https://example.com/ebooks/1",
        "https://www.gutenberg.org/ebooks/0",
        "https://www.gutenberg.org/ebooks/12345678",
        "https://www.gutenberg.org/ebooks/abc",
        "https://evilwikisource.org/wiki/X",
        "https://fr.wikisource.org/wiki/",
        "not a url",
    ],
)
def test_classify_rejects_offline(url: str) -> None:
    """Unsupported URLs raise without any network use."""
    with pytest.raises(UnsupportedSourceError):
        import_source(url, "fr", _no_fetch)


def test_normalize_url_only_changes_scheme() -> None:
    """Only http becomes https."""
    assert normalize_url("http://a.org/x?y=1#z") == "https://a.org/x?y=1#z"


def test_discovers_and_dispatches_new_importer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A new module needs no central declaration to classify and import a URL."""
    classify_source("https://www.gutenberg.org/ebooks/1")
    monkeypatch.setattr(importer_registry, "_REGISTRY", importer_registry._REGISTRY.copy())  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(importers, "__path__", [*importers.__path__, str(tmp_path)])
    (tmp_path / "example_importer.py").write_text(
        "from clet.lib.importers.importer_registry import ImportResult, SourceCapabilities, register_importer\n"
        "@register_importer('example', 'example.org', lambda url: url == 'https://example.org/book',\n"
        "                   capabilities=lambda url: SourceCapabilities(title=True))\n"
        "def import_example(url, language, fetch):\n"
        "    return ImportResult([], url, title=fetch(language).decode())\n",
        encoding="utf-8",
    )
    importer_registry._load_importers.cache_clear()  # pyright: ignore[reportPrivateUsage]
    try:
        assert classify_source("http://example.org/book") == ("example", "https://example.org/book")
        result = import_source("http://example.org/book", "fr", lambda language: language.encode())
        assert (result.source_url, result.title) == ("https://example.org/book", "fr")
        with pytest.raises(UnsupportedSourceError, match=r"example\.org"):
            classify_source("https://unknown.org/book")
    finally:
        sys.modules.pop("clet.lib.importers.example_importer", None)
        importer_registry._load_importers.cache_clear()  # pyright: ignore[reportPrivateUsage]


def test_duplicate_importer_kind_rejected() -> None:
    """Duplicate identifiers cannot silently override an existing importer."""
    classify_source("https://www.gutenberg.org/ebooks/1")
    with pytest.raises(ValueError, match="Duplicate importer"):
        register_importer(
            "gutenberg", "example.org", lambda _url: True, capabilities=lambda _url: SourceCapabilities()
        )(lambda url, _language, _fetch: importer_registry.ImportResult([], url))
