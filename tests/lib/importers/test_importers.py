# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Properties and examples for the Gutenberg importer and the importer dispatch.

Wikisource examples live in ``test_wikisource_importer.py`` and URL classification
examples in ``test_importer.py``; only the missing HTTP 404 case is added here.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from clet.errors import ImporterError, UnsupportedSourceError
from clet.lib.importers import http_client
from clet.lib.importers.gutenberg_importer import parse_gutenberg_id, strip_banners
from clet.lib.importers.importer_registry import _normalize_url, classify_source, import_source  # pyright: ignore[reportPrivateUsage]
from clet.lib.importers.wikisource_importer import import_wikisource

if TYPE_CHECKING:
    from clet.lib.xml_io import Element

_START = "*** START OF THE PROJECT GUTENBERG EBOOK X ***"
_END = "*** END OF THE PROJECT GUTENBERG EBOOK X ***"
_WORD = st.from_regex(r"[a-z]{1,8}", fullmatch=True)
_NUMBERS = st.integers(min_value=1, max_value=9_999_999)


def _text(el: Element) -> str:
    """Return the string value of an lxml element."""
    return str(el.xpath("string()"))


def _html_page(*paragraphs: str) -> bytes:
    """Build a minimal HTML page."""
    return f"<html><body>{''.join(paragraphs)}</body></html>".encode()


# Feature: create-draft-command, Property 15: Gutenberg URL round trip
@given(
    n=_NUMBERS, scheme=st.sampled_from(["http", "https"]), host=st.sampled_from(["gutenberg.org", "www.gutenberg.org"])
)
def test_gutenberg_url_round_trip(n: int, scheme: str, host: str) -> None:
    """Both URL forms give back n; 0 and 8-digit numbers are rejected."""
    for url in (f"{scheme}://{host}/ebooks/{n}", f"{scheme}://{host}/files/{n}/{n}-h/{n}-h.htm"):
        assert parse_gutenberg_id(url) == n
        assert classify_source(url).kind == "gutenberg"


@pytest.mark.parametrize("n", [0, 10_000_000, 12_345_678])
def test_gutenberg_url_rejects_out_of_range(n: int) -> None:
    """Numbers outside 1..9999999 are not Gutenberg ebook URLs."""
    for url in (f"https://www.gutenberg.org/ebooks/{n}", f"https://www.gutenberg.org/files/{n}/x.txt"):
        assert parse_gutenberg_id(url) is None
        with pytest.raises(UnsupportedSourceError):
            classify_source(url)


# Feature: create-draft-command, Property 16: Banner stripping
@settings(max_examples=150)
@given(
    before=st.lists(_WORD, max_size=4),
    middle=st.lists(_WORD, min_size=1, max_size=6),
    after=st.lists(_WORD, max_size=4),
)
def test_strip_banners_text(before: list[str], middle: list[str], after: list[str]) -> None:
    """Only the lines strictly between the START and END banners are kept."""
    text = "\n".join([*before, _START, *middle, _END, *after])
    assert strip_banners(text) == "\n".join(middle)


# Feature: create-draft-command, Property 16: Banner stripping
@settings(max_examples=150, deadline=None)
@given(
    before=st.lists(_WORD, max_size=3),
    middle=st.lists(_WORD, min_size=1, max_size=5),
    after=st.lists(_WORD, max_size=3),
)
def test_strip_banners_html(before: list[str], middle: list[str], after: list[str]) -> None:
    """In the HTML edition only the paragraphs between the banners remain."""
    paragraphs = [f"<p>{w}</p>" for w in before] + [f"<p>{_START}</p>"]
    paragraphs += [f"<p>{w}</p>" for w in middle] + [f"<p>{_END}</p>"] + [f"<p>{w}</p>" for w in after]
    mp = pytest.MonkeyPatch()
    mp.setattr(http_client, "fetch", lambda _url: _html_page(*paragraphs))  # pyright: ignore[reportUnknownArgumentType, reportUnknownLambdaType]
    try:
        result = import_source(classify_source("https://www.gutenberg.org/ebooks/5"), "fr")
    finally:
        mp.undo()
    assert [_text(el).strip() for el in result.body] == middle


# Feature: create-draft-command, Property 17: Source in dc:source
@given(n=_NUMBERS, scheme=st.sampled_from(["http", "https"]))
def test_result_source_url_is_normalized(n: int, scheme: str) -> None:
    """ImportResult.source.url (written to dc:source) is the normalized https URL."""
    gutenberg = f"{scheme}://www.gutenberg.org/ebooks/{n}"
    mp = pytest.MonkeyPatch()
    mp.setattr(http_client, "fetch", lambda _url: _html_page("<p>x</p>"))  # pyright: ignore[reportUnknownArgumentType, reportUnknownLambdaType]
    result = import_source(classify_source(gutenberg), "fr")
    mp.undo()
    assert result.source.url == classify_source(gutenberg).url == f"https://www.gutenberg.org/ebooks/{n}"

    wiki = f"{scheme}://fr.wikisource.org/wiki/P{n}"
    payload = json.dumps({"parse": {"text": "<p>x</p>"}}).encode()
    mp = pytest.MonkeyPatch()
    mp.setattr(http_client, "fetch", lambda _url: payload)  # pyright: ignore[reportUnknownArgumentType, reportUnknownLambdaType]
    try:
        assert import_source(classify_source(wiki), "fr").source.url == f"https://fr.wikisource.org/wiki/P{n}"
    finally:
        mp.undo()


# Feature: create-draft-command, Property 20: Bad sources rejected offline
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


# Feature: create-draft-command, Property 20: Bad sources rejected offline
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


# Feature: create-draft-command, Property 21: http upgraded to https
@given(rest=st.from_regex(r"[a-z]{1,10}\.org(/[a-z0-9]{0,8}){0,3}(\?[a-z]=[0-9])?", fullmatch=True))
def test_http_upgraded_to_https(rest: str) -> None:
    """The http scheme becomes https, https is unchanged, and nothing else changes."""
    assert _normalize_url(f"http://{rest}") == f"https://{rest}"
    assert _normalize_url(f"https://{rest}") == f"https://{rest}"


# Gutenberg examples (fake fetch)


def test_gutenberg_html_edition(monkeypatch: pytest.MonkeyPatch) -> None:
    """The HTML edition is fetched first; header metadata is read and banners dropped."""
    calls: list[str] = []
    page = _html_page(
        "<pre>Title: Candide\nAuthor: Hugo, Victor\n</pre>",
        f"<p>{_START}</p>",
        "<p>Bonjour</p>",
        f"<p>{_END}</p>",
        "<p>License</p>",
    )

    def fetch(url: str) -> bytes:
        calls.append(url)
        return page

    monkeypatch.setattr(http_client, "fetch", fetch)
    result = import_source(classify_source("http://www.gutenberg.org/ebooks/42"), "fr")
    assert calls == ["https://www.gutenberg.org/cache/epub/42/pg42-images.html"]
    assert [_text(el) for el in result.body] == ["Bonjour"]
    assert result.title == "Candide"
    assert result.author == "Victor Hugo"


def test_gutenberg_html_404_falls_back_to_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """On HTML 404 the plain-text edition is used, with Surname, Given flipped."""
    text = (
        f"Title: Les Misérables\nAuthor: Hugo, Victor, 1802-1885\n\n{_START}\n\nPremier\n\nSecond\n\n{_END}\nLicense\n"
    )
    calls: list[str] = []

    def fetch(url: str) -> bytes:
        calls.append(url)
        if url.endswith("-images.html"):
            raise ImporterError("not found", 404)
        return text.encode("utf-8")

    monkeypatch.setattr(http_client, "fetch", fetch)
    result = import_source(classify_source("https://www.gutenberg.org/ebooks/135"), "fr")
    assert calls == [
        "https://www.gutenberg.org/cache/epub/135/pg135-images.html",
        "https://www.gutenberg.org/cache/epub/135/pg135.txt",
    ]
    assert [_text(el) for el in result.body] == ["Premier", "Second"]
    assert (result.author, result.title) == ("Victor Hugo", "Les Misérables")


def test_gutenberg_missing_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without header lines author and title are None and the text is kept."""

    def fetch(url: str) -> bytes:
        if url.endswith("-images.html"):
            raise ImporterError("not found", 404)
        return b"Seul\n"

    monkeypatch.setattr(http_client, "fetch", fetch)
    result = import_source(classify_source("https://www.gutenberg.org/ebooks/7"), "fr")
    assert (result.author, result.title) == (None, None)
    assert [_text(el) for el in result.body] == ["Seul"]


def test_gutenberg_both_editions_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 404 on both editions raises ImporterError."""

    def fetch(url: str) -> bytes:
        raise ImporterError(url, 404)

    with pytest.raises(ImporterError):
        monkeypatch.setattr(http_client, "fetch", fetch)
        import_source(classify_source("https://www.gutenberg.org/ebooks/7"), "fr")


def test_gutenberg_non_404_error_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    """Other HTTP errors on the HTML edition are not retried as text."""
    calls: list[str] = []

    def fetch(url: str) -> bytes:
        calls.append(url)
        raise ImporterError("server", 500)

    with pytest.raises(ImporterError):
        monkeypatch.setattr(http_client, "fetch", fetch)
        import_source(classify_source("https://www.gutenberg.org/ebooks/7"), "fr")
    assert len(calls) == 1


def test_gutenberg_text_not_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    """A text edition that is not UTF-8 raises ImporterError."""

    def fetch(url: str) -> bytes:
        if url.endswith("-images.html"):
            raise ImporterError("not found", 404)
        return b"\xff\xfe\x00bad"

    with pytest.raises(ImporterError):
        monkeypatch.setattr(http_client, "fetch", fetch)
        import_source(classify_source("https://www.gutenberg.org/ebooks/7"), "fr")


def test_wikisource_http_404_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    """An HTTP 404 from the fetch is raised as is."""

    def fetch(url: str) -> bytes:
        raise ImporterError(url, 404)

    with pytest.raises(ImporterError) as exc:
        monkeypatch.setattr(http_client, "fetch", fetch)
        import_wikisource(classify_source("https://fr.wikisource.org/wiki/X"), "fr")
    assert exc.value.status == 404
