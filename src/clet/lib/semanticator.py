# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Add semantic markup (``abbr``, Roman numeral ``span``) to a parsed XHTML document.

Notes:
-----
Adapted from ``se semanticate`` (Standard Ebooks tools). Rules are chosen per element language and run on
Block_Texts collected with :func:`clet.lib.typographer.collect`.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import TYPE_CHECKING

from lxml import etree

from clet.errors import SemanticateError
from clet.i18n import translator
from clet.lib.markup_writer import is_mixed
from clet.lib.semantics.semantics_registry import rule_key, rules_for
from clet.lib.typographer import (
    PROTECTED,
    collect,
    iter_unprotected,
    language,
    new_element,
    place_elements,
    root_language,
)
from clet.lib.xml_io import OPS_NS, XHTML_NS, XML_LANG, XML_WHITESPACE, local_name

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from pathlib import Path

    from clet.lib.semantics.edits import Edit, Piece
    from clet.lib.typographer import Slot
    from clet.lib.typography.tracked import TrackedText
    from clet.lib.xml_io import Element

logger = logging.getLogger(__name__)
_ = translator(__name__)

EPUB_TYPE = f"{{{OPS_NS}}}type"

_IGNORED_TYPES = frozenset({"imprint", "copyright-page", "toc", "loi"})
_SPLIT = re.compile(f"[{re.escape(XML_WHITESPACE)}]+")


def _types(element: Element) -> list[str]:
    """Return the ``epub:type`` tokens of an element (split on XML whitespace only, case kept)."""
    return [token for token in _SPLIT.split(element.get(EPUB_TYPE, "")) if token]


def _body(root: Element) -> Element | None:
    """Return the XHTML ``body`` child of the root, if any."""
    return next((child for child in root if child.tag == f"{{{XHTML_NS}}}body"), None)


def is_ignored(root: Element) -> bool:
    """Tell whether a document is an Ignored_File.

    Args:
        root: The root element.

    Returns:
        True when the ``body`` or a child of the ``body`` has an ``imprint``, ``copyright-page``, ``toc`` or
        ``loi`` ``epub:type`` token.
    """
    body = _body(root)
    if body is None:
        return False
    return any(_IGNORED_TYPES.intersection(_types(element)) for element in (body, *body) if local_name(element))


def _is_semantic(element: Element) -> bool:
    """Tell a Semantic_Element: an ``abbr`` or an element typed ``z3998:roman``."""
    return local_name(element) == "abbr" or "z3998:roman" in _types(element)


def _check_epub_prefix(root: Element, body: Element, *, path: Path) -> None:
    """Refuse a document that binds the ``epub`` prefix to a namespace other than OPS.

    Raises:
        SemanticateError: If the prefix is bound elsewhere, on the root or any body element.
    """
    for element in (root, *body.iter()):
        if not local_name(element):
            continue
        namespace = element.nsmap.get("epub")
        if namespace is not None and namespace != OPS_NS:
            raise SemanticateError(_("error.epub-prefix").format(path=path, namespace=namespace))


def _acceptable(tracked: TrackedText, edit: Edit, key: str) -> bool:
    """Tell whether an edit lies in one text node, entirely in language ``key`` and not yet consumed."""
    if not 0 <= edit.start < edit.end <= len(tracked.text):
        return False
    span = tracked.meta[edit.start : edit.end]
    return span[0].owner >= 0 and all(m.lang == key and m.owner == span[0].owner for m in span)


def record_edits(tracked: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Run the Rule_Sets of every language of a Block_Text and collect the accepted edits.

    Languages run in sorted order, steps in registry order. An edit is kept when all its characters have the
    active language and one text node (``owner >= 0``). Overlapping edits of one step are resolved left-first,
    then longest. Each accepted range gets ``lang = None`` so later steps skip it. ``tracked.text`` is never
    changed, so later steps still see the original characters around a consumed range.

    Args:
        tracked: The Block_Text.
        slots: The text node owning each owner index.

    Returns:
        The accepted edits, in acceptance order. Edits never overlap, and each lies in one node
        (``tracked.meta[edit.start].owner``).
    """
    recorded: list[Edit] = []
    for key in sorted({m.lang for m in tracked.meta if m.lang is not None}):
        tracked.active = key
        for step in rules_for(key):
            last_end = 0
            for edit in sorted(step(tracked, slots), key=lambda e: (e.start, e.start - e.end)):
                if edit.start < last_end or not _acceptable(tracked, edit, key):
                    continue
                last_end = edit.end
                recorded.append(edit)
                for i in range(edit.start, edit.end):
                    tracked.meta[i] = tracked.meta[i]._replace(lang=None)
    return recorded


def _semanticate_block(tracked: TrackedText, slots: Sequence[Slot], *, path: Path) -> bool:
    """Semanticate one Block_Text.

    Args:
        tracked: The Block_Text.
        slots: The text node owning each owner index.
        path: The file path, for messages.

    Returns:
        True if any node changed.
    """
    return _splice(tracked, slots, record_edits(tracked, slots), path=path)


def _build_runs(edits: Sequence[Edit], chars: str, base: int) -> tuple[str, list[tuple[Piece, str]]]:
    """Turn the edits of one text node into its leading plain run and its inserted elements.

    Args:
        edits: The edits of the node, in any order.
        chars: The node characters (NFC).
        base: The Block_Text index of the first character of the node.

    Returns:
        The plain run before the first element, and each element piece with the plain run that follows it
        (its tail).
    """
    # Runs alternate: head, then (element, plain run after it) pairs.
    head = ""
    pairs: list[tuple[Piece, str]] = []

    def plain(value: str) -> None:
        nonlocal head
        if pairs:
            pairs[-1] = (pairs[-1][0], pairs[-1][1] + value)
        else:
            head += value

    pos = 0
    for edit in sorted(edits, key=lambda e: e.start):
        plain(chars[pos : edit.start - base])
        for piece in edit.pieces:
            if piece.tag is None:
                plain(piece.text)
            else:
                pairs.append((piece, ""))
        pos = edit.end - base
    plain(chars[pos:])
    return head, pairs


def _splice(tracked: TrackedText, slots: Sequence[Slot], edits: Sequence[Edit], *, path: Path) -> bool:
    """Apply the recorded edits to their text nodes, inserting ``abbr`` and ``span`` elements.

    A node is assigned only if its new value differs from the NFC of its original value.

    Args:
        tracked: The Block_Text, whose text and owners are unchanged by the rules.
        slots: The text node owning each owner index.
        edits: The accepted edits, each inside one text node.
        path: The file path, for messages.

    Returns:
        True if any node changed.

    Raises:
        SemanticateError: If lxml refuses an assignment.
    """
    by_owner: dict[int, list[Edit]] = {}
    for edit in edits:
        by_owner.setdefault(tracked.meta[edit.start].owner, []).append(edit)
    changed = False
    for owner, group in by_owner.items():
        indices = [i for i, m in enumerate(tracked.meta) if m.owner == owner]
        base = indices[0]
        chars = "".join(tracked.text[i] for i in indices)
        head, pairs = _build_runs(group, chars, base)
        slot = slots[owner]
        element, kind = slot
        original = unicodedata.normalize("NFC", (element.text if kind == "text" else element.tail) or "")
        if head == original and not pairs:
            continue
        changed = True
        try:
            if kind == "text":
                element.text = head
            else:
                element.tail = head
            new: list[Element] = []
            for piece, rest in pairs:
                inserted = new_element(slot, piece.tag or "span")
                inserted.text, inserted.tail = piece.text, rest
                if piece.epub_type:
                    inserted.set(EPUB_TYPE, " ".join(piece.epub_type))
                if piece.xml_lang is not None:
                    inserted.set(XML_LANG, piece.xml_lang)
                new.append(inserted)
            place_elements(slot, new)
        except ValueError as error:
            raise SemanticateError(_("error.assign").format(path=path, reason=error)) from error
    return changed


_CONTEXT = frozenset(" \t\r\n\u00a0\u202f\u201d\u2019\u00bb\u201c\u2018\u00ab")
_SPACES = r"[ \t\r\n\u00a0\u202f]"
# Req 9.3 form (a): a closing quote or spaces + guillemet, then the end; form (b): spaces, an opening quote or
# guillemet (+ spaces), then an uppercase letter.
_FORM_A = re.compile(rf"(?:[\u201d\u2019]|{_SPACES}*\u00bb)?")
_FORM_B = re.compile(rf"{_SPACES}+(?:[\u201c\u2018]|\u00ab{_SPACES}*)?")
_NUMBER_ABBREVIATIONS = frozenset(
    {"p.", "pp.", "t.", "vol.", "chap.", "Chap.", "No.", "Nos.", "Vol.", "Vols.", "vols."}
)
_ABBR_LANGUAGES = frozenset({"fr", "en"})


def _flat(node: Element) -> str:
    r"""Return the Block_Text characters of a node: its text and descendants (``\x00`` protected, ``\x01`` ``br``)."""
    name = local_name(node)
    if name in PROTECTED:
        return "\x00"
    if name == "br":
        return "\x01"
    if not name:
        return ""
    return (node.text or "") + "".join(_flat(child) + (child.tail or "") for child in node)


def _following(abbr: Element, block: Element) -> Iterator[str]:
    r"""Yield the Block_Text characters after an ``abbr``, in chunks, up to the end of its block.

    Args:
        abbr: The ``abbr`` element.
        block: The Block_Text element, an ancestor of ``abbr`` (``abbr`` itself yields nothing).

    Yields:
        The tail of ``abbr``, then its following siblings with their tails, then the same for each ancestor
        below ``block``. A Protected_Element is ``\x00`` and ``br`` is ``\x01``.
    """
    node: Element | None = abbr
    while node is not None and node is not block:
        yield node.tail or ""
        for sibling in node.itersiblings():
            yield _flat(sibling)
            yield sibling.tail or ""
        node = node.getparent()


def _is_end_of_sentence(abbr: Element, block: Element, types: list[str]) -> bool:
    """Tell whether an ``abbr`` ending with ``.`` ends a sentence (Req 9.3, forms (a) and (b))."""
    following = ""
    for chunk in _following(abbr, block):
        following += chunk
        if not _CONTEXT.issuperset(chunk):
            break
    if _FORM_A.fullmatch(following):
        return True
    text = _flat(abbr)
    if "z3998:name-title" in types or text in _NUMBER_ABBREVIATIONS:
        return False
    match = _FORM_B.match(following)
    return match is not None and match.end() < len(following) and unicodedata.category(following[match.end()]) == "Lu"


def _add_token(element: Element, attribute: str, token: str) -> bool:
    """Append a token to a whitespace-separated attribute unless present. Returns True if it was added."""
    tokens = [t for t in _SPLIT.split(element.get(attribute, "")) if t]
    if token in tokens:
        return False
    element.set(attribute, f"{element.get(attribute)} {token}" if tokens else token)
    return True


def _complete_abbr(abbr: Element, block: Element) -> bool:
    """Add ``z3998:initialism``, ``z3998:acronym`` and ``eoc`` to one ``abbr`` (Req 9.1 to 9.3)."""
    text = _flat(abbr)
    types = _types(abbr)
    changed = False
    letters = text[0::2]
    dotted = len(text) >= 2 and len(text) % 2 == 0 and text[1::2] == "." * len(letters)
    if (
        (text in ("AD", "BC") or (dotted and all(unicodedata.category(c) == "Lu" for c in letters)))
        and text != "M."
        and not any(t.startswith("z3998:") or t == "se:compass" for t in types)
    ):
        changed = _add_token(abbr, EPUB_TYPE, "z3998:initialism")
        types = _types(abbr)
    if (
        len(text) >= 2
        and all(unicodedata.category(c) == "Lu" for c in text)
        and not {"z3998:acronym", "z3998:initialism", "z3998:place", "se:era"}.intersection(types)
    ):
        changed = _add_token(abbr, EPUB_TYPE, "z3998:acronym") or changed
    if text.endswith(".") and _is_end_of_sentence(abbr, block, types):
        changed = _add_token(abbr, "class", "eoc") or changed
    return changed


def _complete_abbreviations(body: Element, lang: str | None) -> bool:
    """Run :func:`_complete_abbr` on every unprotected French or English ``abbr`` of the body."""
    changed = False
    for element, element_lang in iter_unprotected(body, lang, leaf=is_mixed):
        is_abbr = local_name(element) == "abbr"
        block = element.getparent() if is_abbr else element
        if block is None or not (is_abbr or is_mixed(element)):
            continue
        for candidate, candidate_lang in (
            iter_unprotected(element, element_lang) if is_mixed(element) else [(element, element_lang)]
        ):
            if local_name(candidate) == "abbr" and rule_key(candidate_lang) in _ABBR_LANGUAGES:
                changed = _complete_abbr(candidate, block) or changed
    return changed


def _epub_tokens(root: Element) -> int:
    """Count the ``epub:type`` tokens of a document."""
    return sum(len(_types(element)) for element in root.iter(etree.Element))


def semanticate_tree(root: Element, *, path: Path) -> bool:
    """Add semantic markup to a parsed XHTML document in place.

    Args:
        root: The root element.
        path: The file path, for messages.

    Returns:
        True if any node changed. False also when the root has no language or the document has no XHTML body
        (a warning is logged).

    Raises:
        SemanticateError: If ``epub`` is bound to a non-OPS namespace, or lxml refuses an assignment.
    """
    if root_language(root, path) is None:
        return False
    body = _body(root)
    if body is None:
        logger.warning(_("warning.no-body").format(path=path))
        return False
    _check_epub_prefix(root, body, path=path)
    prefixes = sorted({p for e in root.iter(etree.Element) for p in e.nsmap if p})
    tokens = _epub_tokens(root)
    changed = False
    root_lang = language(root, None)
    for element, lang in iter_unprotected(body, root_lang, leaf=is_mixed):
        if is_mixed(element) and not _is_semantic(element):
            tracked, slots = collect(element, lang, key_of=rule_key, skip=_is_semantic)
            changed = _semanticate_block(tracked, slots, path=path) or changed
    changed = _complete_abbreviations(body, root_lang) or changed
    if _epub_tokens(root) > tokens:
        etree.cleanup_namespaces(root, top_nsmap={"epub": OPS_NS}, keep_ns_prefixes=prefixes)
    return changed
