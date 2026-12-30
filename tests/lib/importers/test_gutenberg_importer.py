# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Properties and examples for the Gutenberg importer."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from clet.errors import ImporterError, UnsupportedSourceError
from clet.lib.importers import http_client
from clet.lib.importers.gutenberg_importer import parse_gutenberg_id, strip_banners
from clet.lib.importers.importer_registry import classify_source, import_source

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
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(http_client, "fetch", lambda _url: _html_page(*paragraphs))  # pyright: ignore[reportUnknownArgumentType, reportUnknownLambdaType]
        result = import_source(classify_source("https://www.gutenberg.org/ebooks/5"), "fr")
    assert [_text(el).strip() for el in result.body] == middle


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

    monkeypatch.setattr(http_client, "fetch", fetch)
    with pytest.raises(ImporterError):
        import_source(classify_source("https://www.gutenberg.org/ebooks/7"), "fr")


def test_gutenberg_non_404_error_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    """Other HTTP errors on the HTML edition are not retried as text."""
    calls: list[str] = []

    def fetch(url: str) -> bytes:
        calls.append(url)
        raise ImporterError("server", 500)

    monkeypatch.setattr(http_client, "fetch", fetch)
    with pytest.raises(ImporterError):
        import_source(classify_source("https://www.gutenberg.org/ebooks/7"), "fr")
    assert len(calls) == 1


def test_gutenberg_text_not_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    """A text edition that is not UTF-8 raises ImporterError."""

    def fetch(url: str) -> bytes:
        if url.endswith("-images.html"):
            raise ImporterError("not found", 404)
        return b"\xff\xfe\x00bad"

    monkeypatch.setattr(http_client, "fetch", fetch)
    with pytest.raises(ImporterError):
        import_source(classify_source("https://www.gutenberg.org/ebooks/7"), "fr")
