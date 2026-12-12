# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Source importers (Project Gutenberg, Wikisource): classification and dispatch."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit, urlunsplit

from clet.errors import UnsupportedSourceError
from clet.i18n import I18n
from clet.lib import http_client

if TYPE_CHECKING:
    from collections.abc import Callable

    from clet.lib.xml_io import Element

t = I18n(__name__, None)
_ = t.gettranslation

SUPPORTED_HOSTS = "gutenberg.org, www.gutenberg.org, *.wikisource.org"

_GUTENBERG_HOSTS = frozenset({"gutenberg.org", "www.gutenberg.org"})
_GUTENBERG_PATH = re.compile(r"/ebooks/([1-9][0-9]{0,6})/?|/files/([1-9][0-9]{0,6})/.*")


class SourceKind(Enum):
    """Kind of online source a draft text can be imported from."""

    GUTENBERG = "gutenberg"
    WIKISOURCE = "wikisource"


@dataclass(frozen=True)
class ImportResult:
    """Text imported from a source.

    Attributes:
        body: XHTML-namespaced block elements, typography already applied.
        source_url: Normalized https URL, written to dc:source.
        author: Author found in the source, if any.
        title: Title found in the source, if any.
    """

    body: list[Element]
    source_url: str
    author: str | None = None
    title: str | None = None


type Fetch = Callable[[str], bytes]


def normalize_url(url: str) -> str:
    """Upgrade an ``http`` URL to ``https``; change nothing else.

    Args:
        url: The URL given by the user.

    Returns:
        The URL with an ``https`` scheme.

    Raises:
        UnsupportedSourceError: If the scheme is neither http nor https.
    """
    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in ("http", "https"):
        raise UnsupportedSourceError(_("error.unsupported-scheme").format(url=url, hosts=SUPPORTED_HOSTS))
    return urlunsplit(parts._replace(scheme="https"))


def _gutenberg_number(path: str) -> int | None:
    """Return the ebook number of a Gutenberg URL path, or None."""
    m = _GUTENBERG_PATH.fullmatch(path)
    return int(m[1] or m[2]) if m else None


def classify_source(url: str) -> tuple[SourceKind, str]:
    """Classify a source URL without any network access.

    Args:
        url: The ``--source-url`` value.

    Returns:
        The source kind and the normalized https URL.

    Raises:
        UnsupportedSourceError: If the scheme, host or path is not supported.
    """
    normalized = normalize_url(url)
    parts = urlsplit(normalized)
    host = (parts.hostname or "").lower()
    if host in _GUTENBERG_HOSTS and _gutenberg_number(parts.path) is not None:
        return SourceKind.GUTENBERG, normalized
    if host == "wikisource.org" or host.endswith(".wikisource.org"):
        title = parts.path.removeprefix("/wiki/") if parts.path.startswith("/wiki/") else ""
        if title or parse_qs(parts.query).get("title", [""])[0]:
            return SourceKind.WIKISOURCE, normalized
    raise UnsupportedSourceError(_("error.unsupported-source").format(url=url, hosts=SUPPORTED_HOSTS))


def import_source(url: str, language_tag: str, fetch: Fetch = http_client.fetch) -> ImportResult:
    """Import the text of a supported source.

    Args:
        url: The ``--source-url`` value.
        language_tag: Language tag of the book, used for typography.
        fetch: Callable downloading a URL, injectable for tests.

    Returns:
        The imported text and metadata.

    Raises:
        UnsupportedSourceError: If the URL is not a supported source.
        ImporterError: If the download or the content fails.
    """
    # Imported lazily: the importer modules import this one.
    kind, normalized = classify_source(url)
    number = _gutenberg_number(urlsplit(normalized).path)
    if kind is SourceKind.GUTENBERG and number is not None:
        from clet.lib.gutenberg_importer import import_gutenberg

        return import_gutenberg(number, normalized, language_tag, fetch)
    from clet.lib.wikisource_importer import import_wikisource

    return import_wikisource(normalized, language_tag, fetch)
