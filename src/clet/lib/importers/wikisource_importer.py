# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Import the text of a Wikisource page through the MediaWiki parse API."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import parse_qs, quote, unquote, urlsplit

from clet.errors import ImporterError
from clet.i18n import I18n
from clet.lib.importers import html_cleaner, http_client
from clet.lib.importers.importer_registry import (
    ImportResult,
    QualifiedSource,
    SourceCapabilities,
    register_importer,
)
from clet.lib.licenses import LicenseRules

if TYPE_CHECKING:
    import lxml.html

t = I18n(__name__, None)
_ = t.gettranslation

_API = (
    "https://{host}/w/api.php?action=parse&page={title}&prop=text&redirects=1"
    "&disableeditsection=1&disabletoc=1&format=json&formatversion=2"
)


def _page_title(url: str) -> str:
    """Return the decoded page title of a ``/wiki/<Title>`` or ``?title=<Title>`` URL."""
    parts = urlsplit(url)
    if parts.path.startswith("/wiki/"):
        return unquote(parts.path.removeprefix("/wiki/"))
    return parse_qs(parts.query).get("title", [""])[0]


def _get(obj: object, key: str) -> Any:
    """Return ``obj[key]`` if ``obj`` is a JSON object holding it, else None."""
    return cast("dict[str, Any]", obj).get(key) if isinstance(obj, dict) else None


def _find_title(root: lxml.html.HtmlElement) -> str | None:
    """Return the text of the first element with ``epub:type="title"``, if any."""
    for el in root.iter():
        if "title" in (el.get("epub:type") or "").split():
            return " ".join(el.text_content().split()) or None
    return None


def _matches(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host != "wikisource.org" and not host.endswith(".wikisource.org"):
        return False
    title = parts.path.removeprefix("/wiki/") if parts.path.startswith("/wiki/") else ""
    return bool(title or parse_qs(parts.query).get("title", [""])[0])


def _capabilities(_url: str) -> SourceCapabilities:
    license_id = "cc-by-sa-4.0"
    return SourceCapabilities(
        title=True,
        license_rules=LicenseRules(
            default=license_id,
            default_message=_("info.default-license").format(license=license_id),
            warnings={"cc0-1.0": _("warning.cc0").format(license=license_id)},
        ),
    )


@register_importer("wikisource", "*.wikisource.org", _matches, capabilities=_capabilities)
def import_wikisource(source: QualifiedSource, language_tag: str) -> ImportResult:
    """Download a Wikisource page through its host's API and convert it to XHTML.

    The title is read from the first element marked ``epub:type="title"``. The author is not inferred.

    Args:
        source: Classified and normalized Wikisource page URL.
        language_tag: Book language, selecting the typography rules.

    Returns:
        The cleaned body.

    Raises:
        ImporterError: If the download fails, the response is not JSON, the API reports
            an error, the page text is missing, or nothing is left after cleaning.
    """
    host = urlsplit(source.url).netloc
    api_url = _API.format(host=host, title=quote(_page_title(source.url), safe=""))
    data = http_client.fetch(api_url)
    try:
        loaded: Any = json.loads(data.decode("utf-8"))
    except ValueError as e:  # includes UnicodeDecodeError and JSONDecodeError
        raise ImporterError(_("error.not-json").format(url=api_url)) from e
    payload: dict[str, Any] = cast("dict[str, Any]", loaded) if isinstance(loaded, dict) else {}
    if "error" in payload:
        error = _get(payload, "error")
        reason = _get(error, "info") or _get(error, "code") or error
        raise ImporterError(_("error.api").format(host=host, reason=reason))
    text = _get(_get(payload, "parse"), "text")
    if not isinstance(text, str):
        raise ImporterError(_("error.no-text").format(url=api_url))

    root = html_cleaner.parse_html(text.encode("utf-8"))
    title = _find_title(root)
    html_cleaner.clean_wikisource(root)
    body = html_cleaner.to_xhtml(root, language_tag)
    if not any(str(el.xpath("string()")).strip() or len(el) for el in body):
        raise ImporterError(_("error.no-content"))
    return ImportResult(body, source, title=title)
