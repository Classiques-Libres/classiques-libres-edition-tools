# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Import the text of a Project Gutenberg ebook."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from clet.errors import ImporterError
from clet.i18n import translator
from clet.lib.importers import html_cleaner, http_client
from clet.lib.importers.importer_registry import (
    ImportResult,
    QualifiedSource,
    SourceCapabilities,
    register_importer,
)
from clet.lib.xml_io import is_element

if TYPE_CHECKING:
    from clet.lib.xml_io import Element

_ = translator(__name__)

_START = "*** START OF"
_END = "*** END OF"
_CACHE_URL = "https://www.gutenberg.org/cache/epub/{n}/pg{n}"
_GUTENBERG_PATH = re.compile(r"/ebooks/([1-9][0-9]{0,6})/?|/files/([1-9][0-9]{0,6})/.*")
_TITLE_LINE = re.compile(r"^Title:[^\S\n]*(\S[^\n]*)$", re.MULTILINE)
_AUTHOR_LINE = re.compile(r"^Author:[^\S\n]*(\S[^\n]*)$", re.MULTILINE)


def parse_gutenberg_id(url: str) -> int | None:
    """Extract the ebook number from a Project Gutenberg URL.

    Args:
        url: A ``/ebooks/<n>`` or ``/files/<n>/...`` URL on gutenberg.org.

    Returns:
        The ebook number, or None if ``url`` is not a Gutenberg ebook URL.
    """
    parts = urlsplit(url.strip())
    if (parts.hostname or "").lower() not in ("gutenberg.org", "www.gutenberg.org"):
        return None
    match = _GUTENBERG_PATH.fullmatch(parts.path)
    return int(match[1] or match[2]) if match else None


@register_importer(
    "gutenberg",
    "gutenberg.org, www.gutenberg.org",
    lambda url: parse_gutenberg_id(url) is not None,
    capabilities=lambda _url: SourceCapabilities(author=True, title=True),
)
def _import_url(source: QualifiedSource, language_tag: str) -> ImportResult:
    """Import a previously classified Gutenberg URL."""
    number = parse_gutenberg_id(source.url)
    # classify_source only yields URLs accepted by parse_gutenberg_id.
    assert number is not None  # nosec B101 - invariant, not input validation
    return import_gutenberg_with_number(number, source, language_tag)


def strip_banners(text: str) -> str:
    """Keep the lines strictly between the START and END banner lines.

    A missing START banner keeps everything from the first line, a missing END
    banner keeps everything to the last line.

    Args:
        text: The full plain-text ebook.

    Returns:
        The text without Project Gutenberg header and license.
    """
    lines = text.splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if _START in line), 0)
    end = next((i for i in range(start, len(lines)) if _END in lines[i]), len(lines))
    return "\n".join(lines[start:end])


def _flip_author(author: str) -> str:
    """Turn ``Surname, Given[, dates]`` into ``Given Surname``."""
    surname, sep, rest = author.partition(",")
    given = rest.split(",")[0].strip()
    if any(c.isdigit() for c in given):  # second field is dates, e.g. "1694-1778"
        return surname.strip()
    return f"{given} {surname.strip()}" if sep and given else author.strip()


def _parse_header(text: str) -> tuple[str | None, str | None]:
    """Return the ``(author, title)`` found in the ``Title:``/``Author:`` header lines."""
    title = _TITLE_LINE.search(text)
    author = _AUTHOR_LINE.search(text)
    return (_flip_author(author[1]) if author else None, title[1].strip() if title else None)


def _text(node: Element) -> str:
    """Return the text content of an element, comments included."""
    return str(node.xpath("string()"))


def _strip_html_banners(body: Element) -> None:
    """Delete the top-level children holding the banners, and everything around them, in place."""
    children = list(body)
    texts = [_text(c) if is_element(c) else "" for c in children]
    start = next((i for i, s in enumerate(texts) if _START in s), -1)
    end = next((i for i in range(start + 1, len(texts)) if _END in texts[i]), len(texts))
    for child in children[end:]:
        body.remove(child)
    for child in children[: start + 1]:
        body.remove(child)
    if start >= 0:
        body.text = None


def import_gutenberg_with_number(number: int, source: QualifiedSource, language_tag: str) -> ImportResult:
    """Download an ebook from the Project Gutenberg cache and convert it to XHTML.

    The HTML edition is tried first; on an HTTP 404 the plain-text edition is used.

    Args:
        number: Gutenberg ebook number.
        source: Classified and normalized source URL.
        language_tag: Book language, selecting the typography rules.

    Returns:
        The cleaned body with the author and title found in the header, if any.

    Raises:
        ImporterError: If neither edition can be downloaded, or the content is not UTF-8.
    """
    base = _CACHE_URL.format(n=number)
    try:
        root = html_cleaner.parse_html(http_client.fetch(f"{base}-images.html"))
    except ImporterError as e:
        if e.status != 404:
            raise
        txt_url = f"{base}.txt"
        try:
            data = http_client.fetch(txt_url)
        except ImporterError as e2:
            raise ImporterError(_("error.not-available").format(url=txt_url, reason=e2), e2.status) from e2
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as e3:
            raise ImporterError(_("error.not-utf8").format(url=txt_url)) from e3
        author, title = _parse_header(text)
        body = html_cleaner.plain_text_to_paragraphs(strip_banners(text), language_tag)
        return ImportResult(body, source, author, title)

    html_body = root.find("body")
    if html_body is None:
        html_body = root
    author, title = _parse_header(_text(html_body))
    _strip_html_banners(html_body)
    return ImportResult(html_cleaner.to_xhtml(root, language_tag), source, author, title)
