# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Apply the typography rules of each passage's language to a parsed XHTML document.

Notes:
-----
Adapted from ``se typogrify`` (Standard Ebooks tools). The language of an element is its ``xml:lang``, else its
``lang``, else the inherited one. Protected elements are never touched.
"""

from __future__ import annotations

import logging
import unicodedata
from itertools import groupby
from operator import itemgetter
from typing import TYPE_CHECKING, Literal

from clet.errors import TypogrifyError
from clet.i18n import I18n
from clet.lib.cleaner import is_mixed
from clet.lib.language import primary_subtag
from clet.lib.typography.tracked import TrackedText
from clet.lib.typography.typography_registry import rule_key, rules_for

if TYPE_CHECKING:
    from pathlib import Path

    from clet.lib.xml_io import Element

logger = logging.getLogger(__name__)
t = I18n(__name__, None)
_ = t.gettranslation

PROTECTED = frozenset({"pre", "code", "kbd", "samp", "var", "script", "style", "math", "svg"})

_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def _local(node: Element) -> str:
    """Return the local name of an element, or ``""`` for a comment or processing instruction.

    Args:
        node: An lxml node.

    Returns:
        The tag name without namespace.
    """
    tag = node.tag
    return tag.rpartition("}")[2] if isinstance(tag, str) else ""  # pyright: ignore[reportUnnecessaryIsInstance]


def _language(element: Element, inherited: str | None) -> str | None:
    """Return the language of an element.

    Args:
        element: The element.
        inherited: The language of its parent.

    Returns:
        ``xml:lang``, else ``lang``, else ``inherited``. A blank value is kept as is (it means no language).
    """
    value = element.get(_XML_LANG)
    return value if value is not None else element.get("lang", inherited)


def _root_language(root: Element, path: Path) -> str | None:
    """Return the root language, warning about a missing language or a conflict.

    Args:
        root: The root element.
        path: The file path, for messages.

    Returns:
        The language, or ``None`` when the root has none.
    """
    xml_lang = (root.get(_XML_LANG) or "").strip()
    lang = (root.get("lang") or "").strip()
    if not xml_lang and not lang:
        logger.warning(_("warning.no-language").format(path=path))
        return None
    if xml_lang and lang and primary_subtag(xml_lang).lower() != primary_subtag(lang).lower():
        logger.warning(_("warning.language-conflict").format(path=path, xml_lang=xml_lang, lang=lang))
    return _language(root, None)


def _collect(element: Element, lang: str | None) -> tuple[TrackedText, list[tuple[Element, Literal["text", "tail"]]]]:
    r"""Flatten a Block_Text into a :class:`TrackedText`.

    Protected elements become ``\x00`` and ``br`` becomes ``\x01`` (both unowned). Comments and processing
    instructions are skipped, but their tails are text. A tail belongs to the language of the parent.

    Args:
        element: The mixed-content element.
        lang: Its language.

    Returns:
        The tracked text (NFC) and the text node owning each index: ``(element, "text" | "tail")``.
    """
    nodes: list[tuple[Element, Literal["text", "tail"]]] = []
    parts: list[tuple[str, int, str | None]] = []

    def add(value: str | None, owner_element: Element, kind: Literal["text", "tail"], key: str | None) -> None:
        parts.append((unicodedata.normalize("NFC", value or ""), len(nodes), key))
        nodes.append((owner_element, kind))

    def visit(node: Element, node_lang: str | None) -> None:
        key = rule_key(node_lang)
        add(node.text, node, "text", key)
        for child in node:
            name = _local(child)
            if name in PROTECTED:
                parts.append(("\x00", -1, None))
            elif name == "br":
                parts.append(("\x01", -1, None))
            elif name:
                visit(child, _language(child, node_lang))
            add(child.tail, child, "tail", key)

    visit(element, lang)
    return TrackedText.from_parts(parts), nodes


def _apply_rules(tracked: TrackedText, element: Element, *, path: Path, quotes: bool) -> None:
    """Run each Rule_Set present in the text, in sorted key order, and warn about odd quotes.

    Args:
        tracked: The Block_Text, edited in place.
        element: The block element (for ``p`` detection and the warning line).
        path: The file path, for messages.
        quotes: Whether quotes are converted.
    """
    for key in sorted({m.lang for m in tracked.meta if m.lang is not None}):
        tracked.active = key
        odd = rules_for(key)(tracked, quotes=quotes, elements=True, paragraph=_local(element) == "p")
        if odd:
            logger.warning(_("warning.odd-quotes").format(path=path, line=element.sourceline))


def _process_block(element: Element, lang: str | None, *, path: Path, quotes: bool) -> bool:
    """Typogrify one Block_Text (an element with mixed content).

    Args:
        element: The mixed-content element.
        lang: Its language.
        path: The file path, for messages.
        quotes: Whether quotes are converted.

    Returns:
        True if any text changed.
    """
    tracked, nodes = _collect(element, lang)
    _apply_rules(tracked, element, path=path, quotes=quotes)
    return _write_back(tracked, nodes, path=path)


def _write_back(tracked: TrackedText, nodes: list[tuple[Element, Literal["text", "tail"]]], *, path: Path) -> bool:
    """Write the edited characters back to their text and tail nodes, inserting ``sup`` elements.

    A node is assigned only if its new value differs from the NFC of its original value.

    Args:
        tracked: The edited Block_Text.
        nodes: The node owning each index, as returned by :func:`_collect`.
        path: The file path, for messages.

    Returns:
        True if any node changed.

    Raises:
        TypogrifyError: If lxml refuses an assignment.
    """
    chars: list[list[tuple[str, bool]]] = [[] for _ in nodes]
    for char, meta in zip(tracked.text, tracked.meta, strict=True):
        if meta.owner >= 0:
            chars[meta.owner].append((char, meta.sup))
    changed = False
    for (element, kind), node_chars in zip(nodes, chars, strict=True):
        # Runs alternate plain, sup, plain, ...: the first plain run may be empty.
        runs: list[str] = [""]
        sups: list[str] = []
        for sup, group in groupby(node_chars, key=itemgetter(1)):
            run = "".join(c for c, _flag in group)
            if sup:
                sups.append(run)
                runs.append("")
            else:
                runs[-1] = run
        original = unicodedata.normalize("NFC", (element.text if kind == "text" else element.tail) or "")
        if runs[0] == original and not sups:
            continue
        changed = True
        try:
            if kind == "text":
                element.text = runs[0]
            else:
                element.tail = runs[0]
            parent = element.getparent()
            # Comments and processing instructions (tail only) have a function as tag: use the parent.
            anchor = parent if callable(element.tag) else element
            tag = anchor.tag if anchor is not None and not callable(anchor.tag) else ""
            namespace = tag.partition("}")[0] + "}" if tag.startswith("{") else ""
            for k, (word, rest) in enumerate(zip(sups, runs[1:], strict=True)):
                sup = (anchor if anchor is not None else element).makeelement(f"{namespace}sup")
                sup.text, sup.tail = word, rest
                if kind == "text":
                    element.insert(k, sup)
                elif parent is not None:
                    parent.insert(parent.index(element) + 1 + k, sup)
        except ValueError as error:
            raise TypogrifyError(_("error.assign").format(path=path, reason=error)) from error
    return changed


def _walk(element: Element, lang: str | None, *, path: Path, quotes: bool) -> bool:
    """Visit an element: skip protected ones, process mixed ones, recurse into the others.

    Args:
        element: The element to visit.
        lang: The language inherited from its parent.
        path: The file path, for messages.
        quotes: Whether quotes are converted.

    Returns:
        True if any text changed.
    """
    if _local(element) in PROTECTED:
        return False
    lang = _language(element, lang)
    if is_mixed(element):
        return _process_block(element, lang, path=path, quotes=quotes)
    changed = False
    for child in element:
        if _local(child) and _walk(child, lang, path=path, quotes=quotes):
            changed = True
    return changed


def typogrify_tree(root: Element, *, path: Path, quotes: bool) -> bool:
    """Typogrify a parsed XHTML document in place.

    Args:
        root: The root element.
        path: The file path, for messages.
        quotes: Whether straight quotes are converted.

    Returns:
        True if any node changed. False also when the root has no language (a warning is logged).
    """
    if _root_language(root, path) is None:
        return False
    changed = _walk(root, None, path=path, quotes=quotes)
    return _walk_alts(root, None, quotes=quotes) or changed


def _walk_alts(element: Element, lang: str | None, *, quotes: bool) -> bool:
    """Typogrify the ``alt`` attribute of every ``img`` outside protected elements.

    Args:
        element: The element to visit.
        lang: The language inherited from its parent.
        quotes: Whether straight quotes are converted.

    Returns:
        True if any ``alt`` changed.
    """
    name = _local(element)
    if name in PROTECTED:
        return False
    lang = _language(element, lang)
    changed = False
    alt = element.get("alt") if name == "img" else None
    if alt is not None and (key := rule_key(lang)):
        original = unicodedata.normalize("NFC", alt)
        tracked = TrackedText.from_string(original, key)
        tracked.active = key
        rules_for(key)(tracked, quotes=quotes, elements=False, paragraph=False)
        if tracked.text != original:
            element.set("alt", tracked.text)
            changed = True
    for child in element:
        if _local(child) and _walk_alts(child, lang, quotes=quotes):
            changed = True
    return changed
