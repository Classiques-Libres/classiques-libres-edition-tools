# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.importer."""

from __future__ import annotations

import pytest

from clet.errors import UnsupportedSourceError
from clet.lib.importer import SourceKind, classify_source, import_source, normalize_url


def _no_fetch(url: str) -> bytes:
    """Fail the test if called."""
    raise AssertionError(url)


@pytest.mark.parametrize(
    ("url", "kind", "expected"),
    [
        ("https://www.gutenberg.org/ebooks/1234", SourceKind.GUTENBERG, "https://www.gutenberg.org/ebooks/1234"),
        (
            "http://gutenberg.org/files/42/42-h/42-h.htm",
            SourceKind.GUTENBERG,
            "https://gutenberg.org/files/42/42-h/42-h.htm",
        ),
        ("https://fr.wikisource.org/wiki/Candide", SourceKind.WIKISOURCE, "https://fr.wikisource.org/wiki/Candide"),
        (
            "http://wikisource.org/w/index.php?title=Foo",
            SourceKind.WIKISOURCE,
            "https://wikisource.org/w/index.php?title=Foo",
        ),
    ],
)
def test_classify_accepts(url: str, kind: SourceKind, expected: str) -> None:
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
