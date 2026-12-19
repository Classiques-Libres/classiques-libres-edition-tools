# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.importers.http_client (urlopen is patched, no network)."""

from __future__ import annotations

import io
import urllib.error
import urllib.request
from typing import Any

import pytest

from clet.errors import ImporterError
from clet.lib.importers import http_client
from clet.version import get_version_string

URL = "https://example.org/book"


class _Response(io.BytesIO):
    """Context-manager response returning fixed bytes."""


def test_fetch_request_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default timeout is 30 and the User-Agent carries clet/<version>."""
    seen: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float) -> _Response:
        seen["ua"] = request.get_header("User-agent")
        seen["timeout"] = timeout
        return _Response(b"data")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert http_client.fetch(URL) == b"data"
    assert seen == {"ua": f"clet/{get_version_string()}", "timeout": 30.0}


def test_fetch_refuses_non_https(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-https URLs are refused before any connection is opened."""

    def uncalled_urlopen(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("urlopen must not be called")

    monkeypatch.setattr(urllib.request, "urlopen", uncalled_urlopen)
    for url in ("http://example.org/", "file:///etc/passwd", "ftp://example.org/"):
        with pytest.raises(ImporterError) as info:
            http_client.fetch(url)
        assert url in str(info.value)


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (urllib.error.HTTPError(URL, 404, "Not Found", None, None), 404),  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
        (urllib.error.URLError("no route"), None),
        (TimeoutError("timed out"), None),
    ],
)
def test_fetch_maps_failures(monkeypatch: pytest.MonkeyPatch, error: Exception, status: int | None) -> None:
    """HTTP errors, URLError and timeouts become ImporterError with the URL."""

    def fail(*_args: object, **_kwargs: object) -> None:
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    with pytest.raises(ImporterError) as info:
        http_client.fetch(URL)
    assert URL in str(info.value)
    assert info.value.status == status
