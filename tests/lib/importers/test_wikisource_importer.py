# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the Wikisource importer."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from clet.errors import ImporterError
from clet.lib.importers.wikisource_importer import import_wikisource

if TYPE_CHECKING:
    from clet.lib.importers.importer_registry import Fetch

_API = (
    "https://fr.wikisource.org/w/api.php?action=parse&page={}&prop=text&redirects=1"
    "&disableeditsection=1&disabletoc=1&format=json&formatversion=2"
)


def _fetch_json(payload: object, calls: list[str] | None = None) -> Fetch:
    """Return a fake fetch answering with ``payload`` as JSON."""

    def fetch(url: str) -> bytes:
        if calls is not None:
            calls.append(url)
        return json.dumps(payload).encode("utf-8")

    return fetch


@pytest.mark.parametrize(
    ("url", "title"),
    [
        ("https://fr.wikisource.org/wiki/Les_Mis%C3%A9rables/Tome_1", "Les_Mis%C3%A9rables%2FTome_1"),
        ("https://fr.wikisource.org/w/index.php?title=A b&x=1", "A%20b"),
    ],
)
def test_success_single_request_and_cleaning(url: str, title: str) -> None:
    """One API request; noise removed; title and author not inferred."""
    html = '<div><p>Bonjour</p><span class="mw-editsection">edit</span><div class="navbox">n</div></div>'
    calls: list[str] = []
    result = import_wikisource(url, "fr", _fetch_json({"parse": {"text": html}}, calls))
    assert calls == [_API.format(title)]
    assert [el.tag.rpartition("}")[2] for el in result.body] == ["div"]
    assert str(result.body[0].xpath("string()")) == "Bonjour"
    assert (result.source_url, result.author, result.title) == (url, None, None)


@pytest.mark.parametrize(
    "payload",
    [{"error": {"code": "missingtitle", "info": "no page"}}, {"parse": {}}, {"parse": {"text": 3}}, []],
)
def test_api_errors(payload: object) -> None:
    """API errors and missing text raise ImporterError."""
    with pytest.raises(ImporterError):
        import_wikisource("https://fr.wikisource.org/wiki/X", "fr", _fetch_json(payload))


def test_non_json() -> None:
    """A non-JSON answer raises ImporterError."""
    with pytest.raises(ImporterError):
        import_wikisource("https://fr.wikisource.org/wiki/X", "fr", lambda _url: b"<html>")


def test_empty_after_cleaning() -> None:
    """Only noise left means no content."""
    html = '<div class="navbox">x</div><span class="mw-editsection">e</span>'
    with pytest.raises(ImporterError, match="no content"):
        import_wikisource("https://fr.wikisource.org/wiki/X", "fr", _fetch_json({"parse": {"text": html}}))
