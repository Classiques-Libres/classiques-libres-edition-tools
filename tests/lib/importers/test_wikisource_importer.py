# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the Wikisource importer."""

from __future__ import annotations

import json

import pytest

from clet.errors import ImporterError
from clet.lib.importers import http_client
from clet.lib.importers.importer_registry import QualifiedSource, classify_source
from clet.lib.importers.wikisource_importer import import_wikisource

_API = (
    "https://fr.wikisource.org/w/api.php?action=parse&page={}&prop=text&redirects=1"
    "&disableeditsection=1&disabletoc=1&format=json&formatversion=2"
)


def _fetch_json(payload: object, calls: list[str] | None = None):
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
def test_success_single_request_and_cleaning(monkeypatch: pytest.MonkeyPatch, url: str, title: str) -> None:
    """One API request; noise removed; title and author not inferred."""
    html = '<div><p>Bonjour</p><span class="mw-editsection">edit</span><div class="navbox">n</div></div>'
    calls: list[str] = []
    monkeypatch.setattr(http_client, "fetch", _fetch_json({"parse": {"text": html}}, calls))
    result = import_wikisource(QualifiedSource("wikisource", url), "fr")
    assert calls == [_API.format(title)]
    assert [el.tag.rpartition("}")[2] for el in result.body] == ["div"]
    assert str(result.body[0].xpath("string()")) == "Bonjour"
    assert (result.source.url, result.author, result.title) == (url, None, None)


@pytest.mark.parametrize(
    "payload",
    [{"error": {"code": "missingtitle", "info": "no page"}}, {"parse": {}}, {"parse": {"text": 3}}, []],
)
def test_api_errors(monkeypatch: pytest.MonkeyPatch, payload: object) -> None:
    """API errors and missing text raise ImporterError."""
    monkeypatch.setattr(http_client, "fetch", _fetch_json(payload))
    with pytest.raises(ImporterError):
        import_wikisource(QualifiedSource("wikisource", "https://fr.wikisource.org/wiki/X"), "fr")


def test_non_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-JSON answer raises ImporterError."""
    monkeypatch.setattr(http_client, "fetch", lambda _url: b"<html>")  # pyright: ignore[reportUnknownArgumentType, reportUnknownLambdaType]
    with pytest.raises(ImporterError):
        import_wikisource(QualifiedSource("wikisource", "https://fr.wikisource.org/wiki/X"), "fr")


def test_empty_after_cleaning(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only noise left means no content."""
    html = '<div class="navbox">x</div><span class="mw-editsection">e</span>'
    monkeypatch.setattr(http_client, "fetch", _fetch_json({"parse": {"text": html}}))
    with pytest.raises(ImporterError, match="no content"):
        import_wikisource(QualifiedSource("wikisource", "https://fr.wikisource.org/wiki/X"), "fr")


def test_wikisource_http_404_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    """An HTTP 404 from the fetch is raised as is."""

    def fetch(url: str) -> bytes:
        raise ImporterError(url, 404)

    monkeypatch.setattr(http_client, "fetch", fetch)
    with pytest.raises(ImporterError) as exc:
        import_wikisource(classify_source("https://fr.wikisource.org/wiki/X"), "fr")
    assert exc.value.status == 404
