# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Discover, register, and dispatch source importers."""

from __future__ import annotations

import importlib
import pkgutil
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING
from urllib.parse import urlsplit, urlunsplit

from clet.errors import UnsupportedSourceError
from clet.i18n import I18n
from clet.lib import http_client, importers

if TYPE_CHECKING:
    from collections.abc import Callable

    from clet.lib.licenses import LicenseRules
    from clet.lib.xml_io import Element

t = I18n(__name__, None)
_ = t.gettranslation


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
type ImportFunction = Callable[[str, str, Fetch], ImportResult]


@dataclass(frozen=True)
class SourceCapabilities:
    """Metadata and license rules an importer can provide for a source URL.

    Attributes:
        author: The importer may find an author during import.
        title: The importer may find a title during import.
        license_rules: Source-specific defaults and warnings, if any.
    """

    author: bool = False
    title: bool = False
    license_rules: LicenseRules | None = None


@dataclass(frozen=True)
class _Importer:
    kind: str
    hosts: str
    matches: Callable[[str], bool]
    capabilities: Callable[[str], SourceCapabilities]
    import_text: ImportFunction


_REGISTRY: dict[str, _Importer] = {}


def register_importer(
    kind: str, hosts: str, matches: Callable[[str], bool], *, capabilities: Callable[[str], SourceCapabilities]
) -> Callable[[ImportFunction], ImportFunction]:
    """Register an importer and its offline URL predicate.

    Args:
        kind: Unique source identifier.
        hosts: Description of supported hosts for error messages.
        matches: Predicate identifying URLs handled by the importer.
        capabilities: Metadata and license rules for a normalized source URL.

    Returns:
        A decorator registering the import function.

    Raises:
        ValueError: If the source identifier is already registered.
    """

    def register(import_text: ImportFunction) -> ImportFunction:
        if kind in _REGISTRY:
            raise ValueError(f"Duplicate importer: {kind}")
        _REGISTRY[kind] = _Importer(kind, hosts, matches, capabilities, import_text)
        return import_text

    return register


@cache
def _load_importers() -> None:
    """Import built-in importer modules so their decorators register them."""
    for module in pkgutil.iter_modules(importers.__path__, f"{importers.__name__}."):
        if module.name.endswith("_importer"):
            importlib.import_module(module.name)


def _supported_hosts() -> str:
    _load_importers()
    return ", ".join(importer.hosts for importer in _REGISTRY.values())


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
        raise UnsupportedSourceError(_("error.unsupported-scheme").format(url=url, hosts=_supported_hosts()))
    return urlunsplit(parts._replace(scheme="https"))


def classify_source(url: str) -> tuple[str, str]:
    """Classify a source URL without any network access.

    Args:
        url: The ``--source-url`` value.

    Returns:
        The source kind and the normalized https URL.

    Raises:
        UnsupportedSourceError: If the scheme, host or path is not supported.
    """
    normalized = normalize_url(url)
    _load_importers()
    for importer in _REGISTRY.values():
        if importer.matches(normalized):
            return importer.kind, normalized
    raise UnsupportedSourceError(_("error.unsupported-source").format(url=url, hosts=_supported_hosts()))


def source_capabilities(source: tuple[str, str]) -> SourceCapabilities:
    """Return the registered importer's capabilities for a classified source."""
    kind, url = source
    _load_importers()
    return _REGISTRY[kind].capabilities(url)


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
    kind, normalized = classify_source(url)
    return _REGISTRY[kind].import_text(normalized, language_tag, fetch)
