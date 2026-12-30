# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""French semantic steps: name titles, abbreviations and Roman numerals.

Adapted from ``se.formatting.semanticate`` of Standard Ebooks tools, with French rules.
Each step returns candidate :class:`Edit` objects; the driver filters and applies them.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from clet.lib.semantics.edits import Edit, Piece
from clet.lib.semantics.matching import (
    BLOCKING_FOLLOW,
    ROMAN,
    SPACE_RUN,
    boundary_after,
    boundary_before,
    is_upper,
)
from clet.lib.semantics.measurements import metric
from clet.lib.semantics.semantics_registry import register_semantics
from clet.lib.xml_io import local_name

if TYPE_CHECKING:
    from collections.abc import Sequence

    from clet.lib.typographer import Slot
    from clet.lib.typography.tracked import TrackedText

_SP = SPACE_RUN.pattern
_NAME_TITLE = ("z3998:name-title",)
_INITIALISM = ("z3998:initialism",)

_M_DOT = re.compile(r"M\.")
_M_ARTICLE = re.compile(r"(?:de|du|des|le|la)")
_M_ELISION = re.compile(r"d['\u2019][^\W\d_]")
_AFTER_WORD = re.compile(rf"(\w+){_SP}$")
_AFTER_INITIAL = re.compile(rf"\w\.{_SP}$")
_TITLE = re.compile(r"(?:MM\.|(?:Mmes?|Mlles?|Mgrs?|Dr|Pr)\.?)")
_SAINT = re.compile(r"St(?:es|e|s)?\.?")
_SAINT_SEP = re.compile(rf"(?:[-\u2011]|{_SP})")
_PLAIN = re.compile(r"(?:etc\.|cf\.|c\.-à-d\.|ibid\.|éd\.)")
_REFERENCE = re.compile(r"(?:pp|p|t|vol|chap)\.")
_ERA = re.compile(rf"(?:av|apr)\.{_SP}J\.[-\u2011]C\.")
_INITIALISMS = re.compile(r"(?:N\.B\.|P\.-S\.|P\.S\.)")
_TOKEN = re.compile(r"([IVXLCDM]*)([^\W_]*)")
_WORD = re.compile(r"[^\W_]+")
_ORDINALS = frozenset({"e", "er", "re"})
_NOT_ROMAN_FOLLOW = "\u2060\u2e3a"
EXCLUSIONS = frozenset({"MI", "DI", "MIX", "DIX", "CC", "CD", "CV"})
_ROMAN_TYPE = ("z3998:roman",)


def _wrap(start: int, end: int, text: str, epub_type: tuple[str, ...] = ()) -> Edit:
    """Build an Abbr_Wrap edit of ``text[start:end]``."""
    return Edit(start, end, (Piece(text[start:end], "abbr", epub_type, None),))


def _upper_at(text: str, i: int) -> bool:
    """Tell whether ``text[i]`` exists and is an uppercase letter."""
    return i < len(text) and is_upper(text[i])


def _starts_name(text: str, i: int) -> bool:
    """Tell whether a Space_Run then an uppercase letter starts at ``i`` (Req 5.2, 5.3)."""
    space = SPACE_RUN.match(text, i)
    return space is not None and _upper_at(text, space.end())


def _m_follows(text: str, i: int) -> bool:
    """Tell whether what follows ``M.`` at ``i`` is a name start (Req 5.1)."""
    space = SPACE_RUN.match(text, i)
    if space is None:
        return False
    j = space.end()
    if _upper_at(text, j) or _M_ELISION.match(text, j):
        return True
    article = _M_ARTICLE.match(text, j)
    return article is not None and boundary_after(text, article.end())


def _m_preceded_by_name(text: str, i: int) -> bool:
    """Tell whether ``M.`` at ``i`` follows a capitalized word or an initial (Req 5.1)."""
    before = text[:i]
    word = _AFTER_WORD.search(before)
    return (word is not None and is_upper(word.group(1)[0])) or (
        (initial := _AFTER_INITIAL.search(before)) is not None and is_upper(initial.group()[0])
    )


def name_titles(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Find French name titles and the ``N.B.``/``P.S.`` initialisms (Req 5.1 to 5.3, 5.7).

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text (unused).

    Returns:
        Candidate Abbr_Wrap edits, in text order.
    """
    s = text.text
    edits = [
        _wrap(m.start(), m.end(), s, _NAME_TITLE)
        for m in _M_DOT.finditer(s)
        if boundary_before(s, m.start()) and _m_follows(s, m.end()) and not _m_preceded_by_name(s, m.start())
    ]
    edits.extend(
        _wrap(m.start(), m.end(), s, _NAME_TITLE)
        for m in _TITLE.finditer(s)
        if boundary_before(s, m.start()) and _starts_name(s, m.end())
    )
    for m in _SAINT.finditer(s):
        sep = _SAINT_SEP.match(s, m.end())
        if boundary_before(s, m.start()) and sep is not None and _upper_at(s, sep.end()):
            edits.append(_wrap(m.start(), m.end(), s))
    edits.extend(
        _wrap(m.start(), m.end(), s, _INITIALISM) for m in _INITIALISMS.finditer(s) if boundary_before(s, m.start())
    )
    return sorted(edits)


def _number_follows(text: str, i: int) -> bool:
    """Tell whether a Space_Run then a digit or a Roman_Numeral starts at ``i`` (Req 5.5)."""
    space = SPACE_RUN.match(text, i)
    if space is None or space.end() >= len(text):
        return False
    j = space.end()
    if text[j].isdecimal():
        return True
    roman = ROMAN.match(text, j)
    return roman is not None and boundary_after(text, roman.end())


def abbreviations(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Find French abbreviations and the ``av. J.-C.`` era (Req 5.4 to 5.6).

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text (unused).

    Returns:
        Candidate Abbr_Wrap edits, in text order.
    """
    s = text.text
    edits = [_wrap(m.start(), m.end(), s) for m in _PLAIN.finditer(s) if boundary_before(s, m.start())]
    edits.extend(
        _wrap(m.start(), m.end(), s)
        for m in _REFERENCE.finditer(s)
        if boundary_before(s, m.start()) and _number_follows(s, m.end())
    )
    edits.extend(_wrap(m.start(), m.end(), s, ("se:era",)) for m in _ERA.finditer(s) if boundary_before(s, m.start()))
    return sorted(edits)


def _is_ordinal_sup(slot: Slot) -> bool:
    """Tell whether a text node is the text of an Ordinal_Sup (``sup`` holding ``e``, ``er`` or ``re``)."""
    element = slot.element
    if slot.kind != "text" or local_name(element) != "sup" or len(element):
        return False
    return "".join((element.text or "").split()) in _ORDINALS


def _ordinal_follows(text: TrackedText, slots: Sequence[Slot], end: int, token_end: int) -> bool:
    """Tell whether ``text[end:token_end]`` is the whole text of the Ordinal_Sup node right after the numeral."""
    if end >= token_end:
        return False
    owner = text.meta[end - 1].owner
    after = text.meta[end].owner
    return (
        after == owner + 1
        and after < len(slots)
        and all(m.owner == after for m in text.meta[end:token_end])
        and _is_ordinal_sup(slots[after])
    )


def roman_numerals(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Find uppercase Roman numerals, including those before an ordinal ``sup`` (Req 6.1 to 6.8).

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text, indexed by the owner of each character.

    Returns:
        Candidate Roman_Wrap edits, in text order.
    """
    s = text.text
    edits: list[Edit] = []
    for token in _WORD.finditer(s):
        m = _TOKEN.fullmatch(token.group())
        if m is None or not m.group(1):
            continue
        start = token.start()
        end = start + m.end(1)
        word = m.group(1)
        if word in EXCLUSIONS or not ROMAN.fullmatch(word):
            continue
        if len({meta.owner for meta in text.meta[start:end]}) != 1:
            continue
        if m.group(2):
            # Letters after the numeral are allowed only when they are an Ordinal_Sup (Req 6.1b, 6.3, 6.7).
            if not _ordinal_follows(text, slots, end, token.end()) or word in ("C", "D", "L", "M"):
                continue
        else:
            following = s[end : end + 1]
            if word in ("C", "D", "L", "M", "I") or (following and following in BLOCKING_FOLLOW + _NOT_ROMAN_FOLLOW):
                continue
            if following == "." and _upper_at(s, end + 1):
                continue
        edits.append(Edit(start, end, (Piece(word, "span", _ROMAN_TYPE, None),)))
    return edits


register_semantics("fr", (name_titles, abbreviations, metric, roman_numerals))
