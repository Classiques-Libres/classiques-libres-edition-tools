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
from typing import TYPE_CHECKING, Literal, NamedTuple

from clet.errors import TypogrifyError
from clet.i18n import translator
from clet.lib.language import primary_subtag
from clet.lib.markup_writer import is_mixed
from clet.lib.typography.tracked import TrackedText
from clet.lib.typography.typography_registry import rule_key, rules_for
from clet.lib.xml_io import XML_LANG, local_name

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from clet.lib.xml_io import Element

logger = logging.getLogger(__name__)
_ = translator(__name__)

PROTECTED = frozenset({"pre", "code", "kbd", "samp", "var", "script", "style", "math", "svg"})


def language(element: Element, inherited: str | None) -> str | None:
    """Return the language of an element.

    Args:
        element: The element.
        inherited: The language of its parent.

    Returns:
        ``xml:lang``, else ``lang``, else ``inherited``. A blank value is kept as is (it means no language).
    """
    value = element.get(XML_LANG)
    return value if value is not None else element.get("lang", inherited)


def root_language(root: Element, path: Path) -> str | None:
    """Return the root language, warning about a missing language or a conflict.

    Args:
        root: The root element.
        path: The file path, for messages.

    Returns:
        The language, or ``None`` when the root has none.
    """
    xml_lang = (root.get(XML_LANG) or "").strip()
    lang = (root.get("lang") or "").strip()
    if not xml_lang and not lang:
        logger.warning(_("warning.no-language").format(path=path))
        return None
    if xml_lang and lang and primary_subtag(xml_lang).lower() != primary_subtag(lang).lower():
        logger.warning(_("warning.language-conflict").format(path=path, xml_lang=xml_lang, lang=lang))
    return language(root, None)


class Slot(NamedTuple):
    """A text node of a Block_Text: the ``text`` or the ``tail`` of an element."""

    element: Element
    kind: Literal["text", "tail"]


def iter_unprotected(
    element: Element, lang: str | None = None, *, leaf: Callable[[Element], bool] | None = None
) -> Iterator[tuple[Element, str | None]]:
    """Yield every element outside protected ones, with its language, in document order.

    Comments and processing instructions are skipped.

    Args:
        element: The element to start from (yielded first unless protected).
        lang: The language inherited from its parent.
        leaf: Elements for which it returns True are yielded but not descended into.

    Yields:
        ``(element, language)`` pairs.
    """
    if local_name(element) in PROTECTED:
        return
    lang = language(element, lang)
    # Decided before yielding: the caller may edit the element.
    descend = leaf is None or not leaf(element)
    yield element, lang
    if descend:
        for child in element:
            if local_name(child):
                yield from iter_unprotected(child, lang, leaf=leaf)


def _flatten(element: Element) -> str:
    """Return the descendant text and tails of an element, without comments and processing instructions."""
    parts = [element.text or ""]
    for child in element:
        if local_name(child):
            parts.append(_flatten(child))
        parts.append(child.tail or "")
    return "".join(parts)


def collect(
    element: Element,
    lang: str | None,
    *,
    key_of: Callable[[str | None], str | None] = rule_key,
    skip: Callable[[Element], bool] | None = None,
) -> tuple[TrackedText, list[Slot]]:
    r"""Flatten a Block_Text into a :class:`TrackedText`.

    Protected elements become ``\x00`` and ``br`` becomes ``\x01`` (both unowned). Comments and processing
    instructions are skipped, but their tails are text. A tail belongs to the language of the parent.

    Args:
        element: The mixed-content element.
        lang: Its language.
        key_of: Maps a language tag to the key stored with each character.
        skip: Children for which it returns True contribute their flattened text as one unowned,
            language-less part (context only); their tail is processed as usual.

    Returns:
        The tracked text (NFC) and the text node owning each index.
    """
    nodes: list[Slot] = []
    parts: list[tuple[str, int, str | None]] = []

    def add(value: str | None, owner_element: Element, kind: Literal["text", "tail"], key: str | None) -> None:
        parts.append((unicodedata.normalize("NFC", value or ""), len(nodes), key))
        nodes.append(Slot(owner_element, kind))

    def visit(node: Element, node_lang: str | None) -> None:
        key = key_of(node_lang)
        add(node.text, node, "text", key)
        for child in node:
            name = local_name(child)
            if name in PROTECTED:
                parts.append(("\x00", -1, None))
            elif name == "br":
                parts.append(("\x01", -1, None))
            elif name and skip is not None and skip(child):
                parts.append((unicodedata.normalize("NFC", _flatten(child)), -1, None))
            elif name:
                visit(child, language(child, node_lang))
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
        odd = rules_for(key)(tracked, quotes=quotes, elements=True, paragraph=local_name(element) == "p")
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
    tracked, nodes = collect(element, lang)
    _apply_rules(tracked, element, path=path, quotes=quotes)
    return _write_back(tracked, nodes, path=path)


def _runs(node_chars: list[tuple[str, bool]]) -> tuple[str, list[tuple[str, str]]]:
    """Split the characters of one text node into its plain text and its ``sup`` elements.

    Args:
        node_chars: ``(character, sup)`` pairs, in order.

    Returns:
        The leading plain run (possibly empty) and, for each ``sup``, its text and the plain run after it.
    """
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
    return runs[0], list(zip(sups, runs[1:], strict=True))


def new_element(slot: Slot, name: str) -> Element:
    """Create an element named ``name`` in the namespace of the slot's anchor element.

    Args:
        slot: The text node. Comments and processing instructions (tail only) use their parent as anchor.
        name: The local name.

    Returns:
        The new, detached element.
    """
    element = slot.element
    parent = element.getparent()
    anchor = parent if callable(element.tag) else element
    tag = anchor.tag if anchor is not None and not callable(anchor.tag) else ""
    namespace = tag.partition("}")[0] + "}" if tag.startswith("{") else ""
    return (anchor if anchor is not None else element).makeelement(f"{namespace}{name}")


def place_elements(slot: Slot, elements: list[Element]) -> None:
    """Insert elements right after the start of a text node.

    Args:
        slot: The text node: the elements become the first children (``text``) or the next siblings
            (``tail``) of its element.
        elements: The elements, in order.
    """
    element = slot.element
    parent = element.getparent()
    for k, new in enumerate(elements):
        if slot.kind == "text":
            element.insert(k, new)
        elif parent is not None:
            parent.insert(parent.index(element) + 1 + k, new)


def _insert_sups(slot: Slot, sups: list[tuple[str, str]]) -> None:
    """Insert one ``sup`` element per ``(text, tail)`` pair right after the start of a text node.

    Args:
        slot: The text node, as for :func:`place_elements`.
        sups: The text and tail of each ``sup``, in order.
    """
    elements: list[Element] = []
    for word, rest in sups:
        sup = new_element(slot, "sup")
        sup.text, sup.tail = word, rest
        elements.append(sup)
    place_elements(slot, elements)


def _write_back(tracked: TrackedText, nodes: list[Slot], *, path: Path) -> bool:
    """Write the edited characters back to their text and tail nodes, inserting ``sup`` elements.

    A node is assigned only if its new value differs from the NFC of its original value.

    Args:
        tracked: The edited Block_Text.
        nodes: The node owning each index, as returned by :func:`collect`.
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
    for slot, node_chars in zip(nodes, chars, strict=True):
        element, kind = slot
        head, sups = _runs(node_chars)
        original = unicodedata.normalize("NFC", (element.text if kind == "text" else element.tail) or "")
        if head == original and not sups:
            continue
        changed = True
        try:
            if kind == "text":
                element.text = head
            else:
                element.tail = head
            _insert_sups(slot, sups)
        except ValueError as error:
            raise TypogrifyError(_("error.assign").format(path=path, reason=error)) from error
    return changed


def _walk(root: Element, *, path: Path, quotes: bool) -> bool:
    """Process every Block_Text (outermost mixed element) outside protected elements.

    Args:
        root: The root element.
        path: The file path, for messages.
        quotes: Whether quotes are converted.

    Returns:
        True if any text changed.
    """
    changed = False
    for element, lang in iter_unprotected(root, leaf=is_mixed):
        if is_mixed(element):
            changed = _process_block(element, lang, path=path, quotes=quotes) or changed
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
    if root_language(root, path) is None:
        return False
    changed = _walk(root, path=path, quotes=quotes)
    return _walk_alts(root, quotes=quotes) or changed


def _walk_alts(root: Element, *, quotes: bool) -> bool:
    """Typogrify the ``alt`` attribute of every ``img`` outside protected elements.

    Args:
        root: The root element.
        quotes: Whether straight quotes are converted.

    Returns:
        True if any ``alt`` changed.
    """
    changed = False
    for element, lang in iter_unprotected(root):
        alt = element.get("alt") if local_name(element) == "img" else None
        if alt is None or not (key := rule_key(lang)):
            continue
        original = unicodedata.normalize("NFC", alt)
        tracked = TrackedText.from_string(original, key)
        rules_for(key)(tracked, quotes=quotes, elements=False, paragraph=False)
        if tracked.text != original:
            element.set("alt", tracked.text)
            changed = True
    return changed
