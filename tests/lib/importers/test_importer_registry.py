# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the importer registry: URL classification, normalization and dispatch."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st

from clet.errors import UnsupportedSourceError
from clet.lib import importers
from clet.lib.importers import http_client, importer_registry
from clet.lib.importers.importer_registry import (
    SourceCapabilities,
    classify_source,
    import_source,
    register_importer,
)

if TYPE_CHECKING:
    from pathlib import Path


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
        ("https://fr.wikisource.org/wiki/?title=Foo", "wikisource", "https://fr.wikisource.org/wiki/?title=Foo"),
    ],
)
def test_classify_accepts(url: str, kind: str, expected: str) -> None:
    """Supported URLs are classified and upgraded to https."""
    assert classify_source(url).kind == kind
    assert classify_source(url).url == expected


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
        import_source(classify_source(url), "fr")


def test_classify_only_changes_scheme() -> None:
    """Only http becomes https: query and fragment are kept."""
    url = "fr.wikisource.org/wiki/X?y=1#z"
    assert classify_source(f"http://{url}").url == f"https://{url}"


def test_discovers_and_dispatches_new_importer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A new module needs no central declaration to classify and import a URL."""
    classify_source("https://www.gutenberg.org/ebooks/1")
    monkeypatch.setattr(importer_registry, "_REGISTRY", importer_registry._REGISTRY.copy())  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(importers, "__path__", [*importers.__path__, str(tmp_path)])
    (tmp_path / "example_importer.py").write_text(
        "from clet.lib.importers.importer_registry import ImportResult, SourceCapabilities, register_importer\n"
        "@register_importer('example', 'example.org', lambda url: url == 'https://example.org/book',\n"
        "                   capabilities=lambda url: SourceCapabilities(title=True))\n"
        "def import_example(source, language):\n"
        "    return ImportResult([], source, title=language)\n",
        encoding="utf-8",
    )
    importer_registry._load_importers.cache_clear()  # pyright: ignore[reportPrivateUsage]
    try:
        source = classify_source("http://example.org/book")
        assert (source.kind, source.url) == ("example", "https://example.org/book")
        result = import_source(source, "fr")
        assert (result.source.url, result.title) == ("https://example.org/book", "fr")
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
        )(lambda source, _language: importer_registry.ImportResult([], source))


def _html_page(*paragraphs: str) -> bytes:
    """Build a minimal HTML page."""
    return f"<html><body>{''.join(paragraphs)}</body></html>".encode()


@given(n=st.integers(min_value=1, max_value=9_999_999), scheme=st.sampled_from(["http", "https"]))
def test_result_source_url_is_normalized(n: int, scheme: str) -> None:
    """ImportResult.source.url (written to dc:source) is the normalized https URL."""
    gutenberg = f"{scheme}://www.gutenberg.org/ebooks/{n}"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(http_client, "fetch", lambda _url: _html_page("<p>x</p>"))  # pyright: ignore[reportUnknownArgumentType, reportUnknownLambdaType]
        result = import_source(classify_source(gutenberg), "fr")
    assert result.source.url == classify_source(gutenberg).url == f"https://www.gutenberg.org/ebooks/{n}"

    wiki = f"{scheme}://fr.wikisource.org/wiki/P{n}"
    payload = json.dumps({"parse": {"text": "<p>x</p>"}}).encode()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(http_client, "fetch", lambda _url: payload)  # pyright: ignore[reportUnknownArgumentType, reportUnknownLambdaType]
        assert import_source(classify_source(wiki), "fr").source.url == f"https://fr.wikisource.org/wiki/P{n}"


@given(
    scheme=st.sampled_from(["ftp", "file", "mailto", "javascript", ""]),
    host=st.sampled_from(["www.gutenberg.org", "fr.wikisource.org", "example.com"]),
    path=st.sampled_from(["/ebooks/1", "/wiki/X", "/"]),
)
def test_bad_scheme_rejected_without_fetch(scheme: str, host: str, path: str) -> None:
    """A scheme other than http(s) is rejected with zero fetch calls."""
    url = f"{scheme}://{host}{path}" if scheme else f"{host}{path}"
    with pytest.raises(UnsupportedSourceError):
        import_source(classify_source(url), "fr")


@given(
    host=st.sampled_from(["example.com", "evilgutenberg.org", "gutenberg.org.evil.com", "wikisource.org.evil.com"]),
    path=st.sampled_from(["/ebooks/1", "/files/1/x.txt", "/wiki/X", "/"]),
    n=st.integers(min_value=10_000_000, max_value=99_999_999),
)
def test_bad_host_or_number_rejected_without_fetch(host: str, path: str, n: int) -> None:
    """Unknown hosts and out-of-range Gutenberg numbers make zero fetch calls."""
    for url in (f"https://{host}{path}", f"https://www.gutenberg.org/ebooks/{n}"):
        with pytest.raises(UnsupportedSourceError):
            import_source(classify_source(url), "fr")


@given(
    rest=st.from_regex(
        r"([a-z]{1,10}\.)?wikisource\.org/wiki/[A-Za-z0-9]{1,8}(/[a-z0-9]{0,8}){0,2}(\?[a-z]=[0-9])?", fullmatch=True
    )
)
def test_http_upgraded_to_https(rest: str) -> None:
    """The http scheme becomes https, https is unchanged, and nothing else changes."""
    assert classify_source(f"http://{rest}").url == f"https://{rest}"
    assert classify_source(f"https://{rest}").url == f"https://{rest}"
