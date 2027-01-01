# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Title deduction for the ``build-title`` command.

Notes:
-----
Adapted from ``generate_title`` in ``se/formatting.py`` of the Standard Ebooks tools. Strings that upstream
hard-codes in English follow the book language instead (``data/templates/strings``), and French titles get a
no-break space before the colon that separates a title from its subtitle.
"""

from __future__ import annotations

import copy
import functools
import re
from typing import TYPE_CHECKING

from clet.errors import BuildError
from clet.i18n import translator
from clet.lib.language import primary_subtag
from clet.lib.markup import XML_WS, epub_types, xhtml_body
from clet.lib.strings import load_strings
from clet.lib.xml_io import XHTML_NS, XML_LANG, XML_WHITESPACE, is_element, local_name

if TYPE_CHECKING:
    from pathlib import Path

    from clet.lib.xml_io import Element

_ = translator(__name__)

_SECTIONS = {"section", "article"}
_HEADING = re.compile(r"h[1-6]")
_DIVISIONS = {"part", "division", "volume"}
_NBSP = "\u00a0"
_WORD_JOINER = "\u2060"


def book_language(root: Element) -> str:
    """Return the primary subtag of the language of a document.

    Args:
        root: The document root.

    Returns:
        The lowercase primary subtag of ``xml:lang``, else ``lang``; an empty string when there is none.
    """
    return primary_subtag((root.get(XML_LANG) or root.get("lang") or "").strip())


@functools.cache
def _strings(language: str) -> dict[str, str]:
    """Load the book strings once per language.

    Args:
        language: A non-empty primary subtag.

    Returns:
        The strings, with the English fallback applied.
    """
    return load_strings(language)


def book_strings(language: str) -> dict[str, str]:
    """Return the book strings of a language (cached; call it only when a string is needed).

    Args:
        language: The primary subtag; an empty string means English.

    Returns:
        The strings, with the English fallback applied. The mapping is shared: do not modify it.
    """
    return _strings(language or "en")


def separator(language: str) -> str:
    """Return the separator between a title and its subtitle.

    Args:
        language: The primary subtag.

    Returns:
        A colon and a space, preceded by a no-break space for French.
    """
    return f"{_NBSP}: " if language == "fr" else ": "


def text_of(node: Element) -> str:
    """Return the text content of an element, without comments and processing instructions.

    Args:
        node: The element.

    Returns:
        The text of the element and its descendants.
    """
    parts = [node.text or ""]
    for child in node:
        if is_element(child):
            parts.append(text_of(child))
        parts.append(child.tail or "")
    return "".join(parts)


def without_notes(node: Element) -> Element:
    """Copy an element without its ``noteref`` descendants.

    Args:
        node: The element.

    Returns:
        A detached copy; the tail text of each removed descendant is kept.
    """
    work = copy.deepcopy(node)
    for note in [n for n in work.iterdescendants() if is_element(n) and "noteref" in epub_types(n)]:
        parent = note.getparent()
        if parent is None:
            continue
        if note.tail:
            previous = note.getprevious()
            if previous is None:
                parent.text = (parent.text or "") + note.tail
            else:
                previous.tail = (previous.tail or "") + note.tail
        parent.remove(note)
    return work


def _normalize(title: str, language: str) -> str:
    """Normalize the whitespace of a title.

    Args:
        title: The raw title.
        language: The primary subtag.

    Returns:
        The title without word joiners, with runs of XML_Whitespace collapsed to one space, trimmed, and
        with each NBSP replaced by a space unless the language is French.
    """
    title = title.replace(_WORD_JOINER, "")
    if language != "fr":
        title = title.replace(_NBSP, " ")
    return XML_WS.sub(" ", title).strip(XML_WHITESPACE)


def _from_hgroup(hgroup: Element, language: str, path: Path) -> str:
    """Form the title from a Title_Hgroup.

    Args:
        hgroup: The Title_Hgroup.
        language: The primary subtag.
        path: The file, for error messages.

    Returns:
        The raw title.

    Raises:
        BuildError: If the hgroup has no ancestor section or no child element.
    """
    section = next((a for a in hgroup.iterancestors() if local_name(a) in _SECTIONS), None)
    if section is None:
        raise BuildError(_("error.hgroup-no-section").format(path=path))
    children = [c for c in without_notes(hgroup) if is_element(c)]
    if not children:
        raise BuildError(_("error.hgroup-empty").format(path=path))
    tokens = set(epub_types(section))
    if not tokens & _DIVISIONS and ("halftitlepage" in tokens or "title" in epub_types(children[0])):
        children = [c for c in children if "subtitle" not in epub_types(c)]
    return separator(language).join(text_of(c) for c in children[:2])


def _type_title(token: str, language: str) -> str:
    """Return the title for a front or back matter type.

    Args:
        token: An ``epub:type`` token without colon.
        language: The primary subtag.

    Returns:
        The book string for the type, else the token as words.
    """
    if text := book_strings(language).get(f"title-type-{token}"):
        return text
    words = token.replace("-", " ")
    return (
        " ".join(w[:1].upper() + w[1:] for w in words.split(" ")) if language == "en" else words[:1].upper() + words[1:]
    )


def _lone_section_title(body: Element, language: str) -> str:
    """Deduce a title from the types of the last section that has no sibling element.

    Args:
        body: The ``body`` element.
        language: The primary subtag.

    Returns:
        The title, or an empty string.
    """
    lone = [
        s
        for s in body.iter()
        if is_element(s)
        and local_name(s) in _SECTIONS
        and (parent := s.getparent()) is not None
        and sum(is_element(c) for c in parent) == 1
    ]
    for token in epub_types(lone[-1]) if lone else []:
        if token == "z3998:frontispiece":  # nosec B105 - epub:type token, not a password
            return book_strings(language)["title-frontispiece"]
        if ":" not in token:
            return _type_title(token, language)
    return ""


def generate_title(root: Element, *, path: Path) -> str:
    """Deduce the title of an XHTML document from its headings and semantics.

    Args:
        root: The document root.
        path: The file, for error messages.

    Returns:
        The normalized title, or an empty string when no rule applies.

    Raises:
        BuildError: If a title ``hgroup`` has no ancestor section or no child element.
    """
    language = book_language(root)
    body = xhtml_body(root)
    if body is None:
        return ""
    if any(local_name(s) in _SECTIONS and "titlepage" in epub_types(s) for s in body.iter() if is_element(s)):
        return _normalize(book_strings(language)["title-titlepage"], language)
    top = next((c for c in body if is_element(c) and local_name(c) in _SECTIONS | {"nav"}), None)
    if top is not None:
        hgroup = next(
            (
                h
                for h in top.iterdescendants(f"{{{XHTML_NS}}}hgroup")
                if not any(_titles_itself(a) for a in h.iterancestors())
            ),
            None,
        )
        if hgroup is not None:
            return _normalize(_from_hgroup(hgroup, language, path), language)
        if (
            heading := next(
                (h for h in top.iterdescendants() if is_element(h) and _HEADING.fullmatch(local_name(h))), None
            )
        ) is not None:
            return _normalize(text_of(without_notes(heading)), language)
    return _normalize(_lone_section_title(body, language), language)


def _titles_itself(ancestor: Element) -> bool:
    """Tell whether an ancestor has its own heading, so that an ``hgroup`` below it is not a title.

    Args:
        ancestor: An ancestor of an ``hgroup``.

    Returns:
        True if it has an ``h1`` to ``h6`` child, or a ``header`` child without ``hgroup`` child.
    """
    return any(
        is_element(c)
        and (
            _HEADING.fullmatch(local_name(c))
            or (local_name(c) == "header" and not any(local_name(g) == "hgroup" for g in c))
        )
        for c in ancestor
    )


def title_elements(root: Element) -> list[Element]:
    """Return the ``title`` elements that are children of ``head``.

    Args:
        root: The document root.

    Returns:
        The Title_Elements, in document order.
    """
    return [
        title
        for head in root.iterchildren(f"{{{XHTML_NS}}}head")
        for title in head.iterchildren(f"{{{XHTML_NS}}}title")
    ]


def set_title(root: Element, title: str) -> bool:
    """Set the text of every Title_Element, removing its child elements.

    Args:
        root: The document root.
        title: The title.

    Returns:
        True if something changed.
    """
    changed = False
    for element in title_elements(root):
        if element.text == title and len(element) == 0:
            continue
        for child in list(element):
            element.remove(child)
        element.text = title
        changed = True
    return changed
