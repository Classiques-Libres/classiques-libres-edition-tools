# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Fill the packaged draft templates with metadata and book-language strings."""

from __future__ import annotations

import copy
import re
from datetime import UTC, datetime
from importlib import resources
from typing import TYPE_CHECKING

from lxml import etree

from clet.errors import CletError
from clet.i18n import I18n
from clet.lib.slug import author_slug, slugify
from clet.lib.typography.typography_registry import apply_typography
from clet.lib.xml_io import XHTML_NS, Element, parse_xml

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from clet.lib.importers.importer_registry import QualifiedSource
    from clet.lib.licenses import License

t = I18n(__name__, None)
_ = t.gettranslation

_TEMPLATES = resources.files("clet") / "data" / "templates"
_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
_PLACEHOLDER = re.compile(r"\{\{(T:)?([A-Za-z0-9_-]+)\}\}")

# Ids of optional blocks per template: removed when a placeholder inside has no value.
_OPTIONAL_BLOCKS: dict[str, tuple[str, ...]] = {
    "colophon.xhtml": ("translator", "illustrator", "source", "email"),
    "titlepage.xhtml": ("translator", "illustrator"),
    "uncopyright.xhtml": ("source-credit",),
}


def _own_strings(element: Element) -> list[str]:
    """Return the text and attribute values of an element (not its tail)."""
    return [element.text or "", *(str(v) for v in element.attrib.values())]


def _is_unresolved(element: Element, values: Mapping[str, str | None]) -> bool:
    """Tell whether the element holds a ``{{NAME}}`` placeholder with no value."""
    return any(not m[1] and values.get(m[2]) is None for s in _own_strings(element) for m in _PLACEHOLDER.finditer(s))


def _remove(element: Element) -> None:
    """Remove an element, keeping the indentation that followed it."""
    parent = element.getparent()
    if parent is None:
        return
    if element.getnext() is None:
        previous = element.getprevious()
        if previous is not None:
            previous.tail = element.tail
        else:
            parent.text = element.tail
    parent.remove(element)


def _remove_with_dependents(elements: Sequence[Element], root: Element) -> None:
    """Remove elements and, transitively, every element refining one of their ids."""
    ids = {e.get("id") for e in elements} - {None}
    for element in elements:
        _remove(element)
    while ids:
        dependents = [e for e in root.iter("*") if e.get("refines", "")[1:] in ids]
        ids = {e.get("id") for e in dependents} - {None}
        for element in dependents:
            _remove(element)


def _remove_cover(root: Element) -> None:
    """Remove the cover metadata, manifest item and spine itemref (drafts have no cover)."""
    doomed = [
        e
        for e in root.iter("*")
        if (etree.QName(e).localname == "meta" and e.get("name") == "cover")
        or (etree.QName(e).localname == "item" and e.get("id") == "cover.xhtml")
        or (etree.QName(e).localname == "itemref" and e.get("idref") == "cover.xhtml")
    ]
    _remove_with_dependents(doomed, root)


def _substitute(
    name: str, text: str, values: Mapping[str, str | None], strings: Mapping[str, str], language_tag: str
) -> str:
    """Replace placeholders in one string; the replacement is never rescanned.

    Raises:
        CletError: If a placeholder has no value (internal bug).
    """

    def replace(match: re.Match[str]) -> str:
        found = strings.get(match[2]) if match[1] else values.get(match[2])
        if found is None:
            raise CletError(_("error.unresolved-placeholder").format(name=name, text=text))
        return apply_typography(language_tag, found) if match[1] else found

    return _PLACEHOLDER.sub(replace, text)


def fill_template(
    name: str, values: Mapping[str, str | None], strings: Mapping[str, str], language_tag: str
) -> Element:
    """Load a packaged template and fill it.

    Replacement happens on in-memory strings, so lxml escapes values once on
    serialization. ``{{T:key}}`` strings get the typography of ``language_tag``;
    ``values`` are inserted exactly as given. Placeholders whose value is
    ``None`` (or absent) remove their optional block, or else their element and
    every element refining it. Cover references are removed from the OPF.

    Args:
        name: Template file name, e.g. ``colophon.xhtml``.
        values: Placeholder name to value; ``None`` means "not available".
            ``LANGUAGE`` defaults to ``language_tag``.
        strings: Book-language strings for ``{{T:key}}``.
        language_tag: Book language tag, written as given on the root.

    Returns:
        The filled tree.

    Raises:
        CletError: If a template placeholder has no value (internal bug).
    """
    values = {"LANGUAGE": language_tag, **values}
    root = parse_xml((_TEMPLATES / name).read_bytes())

    for block_id in _OPTIONAL_BLOCKS.get(name, ()):
        block = next((e for e in root.iter("*") if e.get("id") == block_id), None)
        if block is not None and any(_is_unresolved(e, values) for e in block.iter("*")):
            _remove(block)
    _remove_with_dependents([e for e in root.iter("*") if e is not root and _is_unresolved(e, values)], root)
    if name.endswith(".opf"):
        _remove_cover(root)

    for element in root.iter("*"):
        if element.text:
            element.text = _substitute(name, element.text, values, strings, language_tag)
        if element.tail:
            element.tail = _substitute(name, element.tail, values, strings, language_tag)
        for key, value in element.attrib.items():
            element.set(key, _substitute(name, str(value), values, strings, language_tag))

    if root.tag == f"{{{XHTML_NS}}}html":
        root.set(_XML_LANG, language_tag)
        root.set("lang", language_tag)
    elif etree.QName(root).localname == "package":
        root.set(_XML_LANG, language_tag)
        for element in root.iter("{http://purl.org/dc/elements/1.1/}language"):
            element.text = language_tag
    return root


def _utc_stamp(now: datetime | None) -> str:
    """Format a datetime (default: now) as UTC ``YYYY-MM-DDTHH:MM:SSZ``."""
    return (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def opf_values(
    *,
    authors: Sequence[str],
    title: str,
    license_: License,
    source: QualifiedSource | None,
    translator: str | None = None,
    illustrator: str | None = None,
    now: datetime | None = None,
) -> dict[str, str | None]:
    """Build the placeholder values of ``content.opf``.

    Args:
        authors: Author names; the first one fills ``{{AUTHOR}}``.
        title: Book title.
        license_: The selected license; its URL fills ``dc:rights`` and ``cc:license``.
        source: Qualified source, or None.
        translator: Translator name, or None.
        illustrator: Illustrator name, or None.
        now: Timestamp for created/modified (default: current UTC time).

    Returns:
        Values for ``fill_template``; everything not listed stays absent (None).
    """
    stamp = _utc_stamp(now)
    return {
        "IDENTIFIER": f"http://classiqueslibres.org/ebooks/{author_slug(authors)}/{slugify(title)}",
        "TITLE": title,
        "AUTHOR": authors[0],
        "TRANSLATOR": translator,
        "ILLUSTRATOR": illustrator,
        "LICENSE": license_.url,
        "LICENSE_URL": license_.url,
        "SOURCE_URL": source.url if source else None,
        "CREATED": stamp,
        "MODIFIED": stamp,
    }


def add_authors(root: Element, authors: Sequence[str]) -> None:
    """Duplicate the ``author-1`` metadata group of an OPF for each extra author.

    Each copy gets id ``author-N`` and its ``refines`` rewritten to match.

    Args:
        root: The filled OPF tree (modified in place).
        authors: All author names; ``authors[0]`` is already in the tree.
    """
    group = [e for e in root.iter("*") if e.get("id") == "author-1" or e.get("refines") == "#author-1"]
    if len(authors) < 2 or not group:
        return
    anchor = group[-1]
    for number, author in enumerate(authors[1:], start=2):
        for original in group:
            clone = copy.deepcopy(original)
            clone.tail = original.tail
            if clone.get("id"):
                clone.set("id", f"author-{number}")
                clone.text = author
            else:
                clone.set("refines", f"#author-{number}")
            anchor.addnext(clone)
            anchor = clone


def fill_content_opf(
    *,
    authors: Sequence[str],
    title: str,
    license_: License,
    source: QualifiedSource | None,
    strings: Mapping[str, str],
    language_tag: str,
    translator: str | None = None,
    illustrator: str | None = None,
    now: datetime | None = None,
) -> Element:
    """Fill ``content.opf`` including one ``dc:creator`` per author."""
    values = opf_values(
        authors=authors,
        title=title,
        license_=license_,
        source=source,
        translator=translator,
        illustrator=illustrator,
        now=now,
    )
    root = fill_template("content.opf", values, strings, language_tag)
    add_authors(root, authors)
    return root


def uncopyright_strings(strings: Mapping[str, str], license_: License) -> dict[str, str]:
    """Map ``license-<id>-*`` strings onto the generic ``uncopyright-*`` keys."""
    mapped = dict(strings)
    for generic, specific in (
        ("uncopyright-heading", "heading"),
        ("uncopyright-notice-before", "notice-before"),
        ("uncopyright-license-name", "name"),
        ("uncopyright-notice-after", "notice-after"),
    ):
        mapped[generic] = strings[f"license-{license_.id}-{specific}"]
    return mapped


def uncopyright_values(license_: License, source: QualifiedSource | None) -> dict[str, str | None]:
    """Build the values of ``uncopyright.xhtml``."""
    return {
        "LICENSE_URL": license_.url,
        "SOURCE_URL": source.url if source else None,
    }


def fill_uncopyright(
    *, license_: License, source: QualifiedSource | None, strings: Mapping[str, str], language_tag: str
) -> Element:
    """Fill ``uncopyright.xhtml`` for the selected license."""
    return fill_template(
        "uncopyright.xhtml",
        uncopyright_values(license_, source),
        uncopyright_strings(strings, license_),
        language_tag,
    )


def colophon_values(
    *,
    title: str,
    authors: Sequence[str],
    email: str | None,
    translator: str | None,
    illustrator: str | None,
    source: QualifiedSource | None,
) -> dict[str, str | None]:
    """Build the values of ``colophon.xhtml``; absent options drop their block."""
    return {
        "TITLE": title,
        "AUTHOR": ", ".join(authors),
        "EMAIL": email,
        "TRANSLATOR": translator,
        "ILLUSTRATOR": illustrator,
        "SOURCE_URL": source.url if source else None,
    }


def fill_colophon(
    *,
    title: str,
    authors: Sequence[str],
    email: str | None,
    translator: str | None,
    illustrator: str | None,
    source: QualifiedSource | None,
    strings: Mapping[str, str],
    language_tag: str,
) -> Element:
    """Fill ``colophon.xhtml``."""
    values = colophon_values(
        title=title,
        authors=authors,
        email=email,
        translator=translator,
        illustrator=illustrator,
        source=source,
    )
    return fill_template("colophon.xhtml", values, strings, language_tag)
