# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""English semantic rules (name titles, initialisms, abbreviations, measurements, times and eras).

Adapted from ``se.formatting.semanticate`` of Standard Ebooks tools
(https://github.com/standardebooks/tools). Each step returns candidate :class:`Edit` objects;
acceptance and overlap resolution belong to the Semanticator driver.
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

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from clet.lib.typographer import Slot
    from clet.lib.typography.tracked import TrackedText

_NAME_TITLE = ("z3998:name-title",)
_INITIALISM = ("z3998:initialism",)

_TITLES = re.compile(
    r"(?:Capt|Col|Drs|Dr|Esq|Fr|Hon|Lieut|Lt|MM|Mdlle|Messers|Messrs|Mlles|Mlle|Mmes|Mme|Mon|Mr|Mrs|Ms|Prof|Pvt|Rev)\."
)
_M_DOT = re.compile(r"M\.")
_M_WORDS = ("le", "la", "des", "de", "von", "van")
_M_PREVIOUS_WORDS = frozenset({"an", "letter", "the"})
_PREVIOUS_WORD = re.compile(r"([^\W_]+\.?)" + SPACE_RUN.pattern + r"$")
_SAINT = re.compile(r"St\.")

_NAMED_INITIALISMS = {
    **dict.fromkeys(("MP", "HMS", "SS", "NB", "WC", "IOU"), _INITIALISM),
    **dict.fromkeys(("RA", "MA", "MD", "KC", "QC"), ("z3998:initialism", "z3998:name-title")),
    "USA": ("z3998:initialism", "z3998:place"),
}
_COMPASS_LETTERS = frozenset("NESW")
_LETTERS_WITH_DOTS = re.compile(r"(?:[A-Z]\.?){2,3}")

_PLAIN_ABBREVIATIONS = re.compile(
    r"(?:Bros|Mt|Jr|etc|ed|Vols|Vol|vols|vol|Co|Inc|Ltd|Gov|gov|MSS|MS|Viz|viz|Cf|cf|Vs|vs|Ff|ff|Lib|lib"
    r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\."
)
_NUMBERED = re.compile(r"(?:Chap|chap|Nos|No|pp|p)\.")
_INST = re.compile(r"inst\.")
_LATIN_INITIALISMS = re.compile(r"i\.e\.|I\.e\.|e\.g\.|E\.g\.|P\.P\.S\.|P\.S\.")
_PH_D = re.compile(r"Ph\.?(?:" + SPACE_RUN.pattern + r")?D\.?")
_GIVEN_NAMES = re.compile(r"(?:Thos|Jas|Chas|Wm)\.")
_DIMENSIONS = re.compile(r"[1-4]D")


_NBSP = "\u00a0"
_FRACTIONS = "½¼¾⅙⅚⅛⅜⅝⅞"
_IMPERIAL = re.compile(
    rf"(?<![\d{_FRACTIONS}$£,])[\d{_FRACTIONS}]+(?P<space>{SPACE_RUN.pattern})?"
    r"(?P<unit>yds|yd|ft|mi|pt|qt|gal|oz|lbs|lb|in)(?P<dot>\.)?"
)
_AFTER_NO_OR_NUMBER = re.compile(rf"(?:No\.|no\.|Number|number){SPACE_RUN.pattern}$")
_SPEED = re.compile(rf"(?<!\d)\d+(?P<space>{SPACE_RUN.pattern})?(?P<unit>(?i:m\.?p\.?h|h\.?p))(?P<dot>\.)?")

_STANDALONE_TIME = re.compile(rf"[ap]\.(?:{SPACE_RUN.pattern})?m\.")
_AFTER_NUMBER = re.compile(rf"\d(?:{SPACE_RUN.pattern})?$")
_TIME = re.compile(rf"\d{{1,2}}(?P<space>{SPACE_RUN.pattern})?(?P<unit>(?i:[ap]\.?m\.?))")
_TV = re.compile(r"TV|T\.V\.")
_ERA = re.compile(r"AD|A\.D\.|BC|B\.C\.")
_ERA_TYPES = ("se:era", "z3998:initialism")
_SHILLINGS_PENCE = re.compile(r"(?<=\d)[sd]\.")
_BOOK_FORMAT = re.compile(r"(?:12|16|18|32|48|64)mo|4to|8vo")
_ROMAN_TYPE = ("z3998:roman",)
_ROMAN_WORD = re.compile(r"[^\W\d_]+")
_ROMAN_UPPER = re.compile(r"([IVXLCDM]+)(st|nd|rd|th)?")
_ROMAN_EXCLUDED = frozenset({"mi", "di", "mix"})
_OBSCURED = "\u2060\u2e3a"


def _scan(pattern: re.Pattern[str], text: str) -> Iterator[re.Match[str]]:
    """Yield the matches of a pattern that have a Word_Boundary_Before."""
    return (m for m in pattern.finditer(text) if boundary_before(text, m.start()))


def _start(edit: Edit) -> int:
    """Return the start of an edit (sort key)."""
    return edit.start


def _ends_cleanly(text: str, m: re.Match[str]) -> bool:
    """Tell whether a match ends with ``.`` or has a Word_Boundary_After without a blocking follower (Req 4.3, 4.4)."""
    end = m.end()
    return m.group().endswith(".") or (boundary_after(text, end) and text[end : end + 1] not in tuple(BLOCKING_FOLLOW))


def _clean_end(text: str, end: int) -> bool:
    """Tell whether ``end`` has a Word_Boundary_After and no blocking follower (Req 4.4)."""
    return boundary_after(text, end) and text[end : end + 1] not in tuple(BLOCKING_FOLLOW)


def _same_node(text: TrackedText, start: int, end: int) -> bool:
    """Tell whether ``[start, end)`` lies in the node that owns the character before ``start`` (Req 7.7)."""
    owner = text.meta[start - 1].owner
    return all(meta.owner == owner for meta in text.meta[start:end])


def _abbr(text: str, types: tuple[str, ...] = ()) -> Piece:
    """Build an ``abbr`` piece."""
    return Piece(text, "abbr", types, None)


def _wrap(m: re.Match[str], types: tuple[str, ...] = (), *, text: str | None = None, lang: str | None = None) -> Edit:
    """Build the Abbr_Wrap edit of a match, optionally rewriting its text."""
    return Edit(m.start(), m.end(), (Piece(m.group() if text is None else text, "abbr", types, lang),))


def _excluded_m_context(text: str, start: int) -> bool:
    """Tell whether ``M.`` at ``start`` follows a name, ``an``, ``letter``, ``the`` or an initial."""
    previous = _PREVIOUS_WORD.search(text, 0, start)
    if previous is None:
        return False
    word = previous.group(1)
    bare = word.removesuffix(".")
    initial = len(bare) == 1 and is_upper(bare)
    name = word == bare and len(bare) > 1 and is_upper(bare[0]) and all(c.islower() for c in bare[1:])
    return initial or name or word in _M_PREVIOUS_WORDS


def _m_followed_by_name(text: str, end: int) -> bool:
    """Tell whether a Space_Run then a capitalised word or a particle follows ``end``."""
    space = SPACE_RUN.match(text, end)
    if space is None:
        return False
    i = space.end()
    if text[i : i + 1] and is_upper(text[i]) and text[i + 1 : i + 2].islower():
        return True
    return any(text.startswith(word, i) and boundary_after(text, i + len(word)) for word in _M_WORDS)


def name_titles(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Mark up English name titles (Req 8.1, 8.2).

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text (unused).

    Returns:
        Candidate Abbr_Wrap edits.
    """
    del slots
    s = text.text
    edits = [_wrap(m, _NAME_TITLE) for m in _scan(_TITLES, s)]
    edits += [
        _wrap(m, _NAME_TITLE)
        for m in _scan(_M_DOT, s)
        if _m_followed_by_name(s, m.end()) and not _excluded_m_context(s, m.start())
    ]
    edits += [_wrap(m, _NAME_TITLE if s[m.end() : m.end() + 1] == "\u00a0" else ()) for m in _scan(_SAINT, s)]
    return sorted(edits, key=_start)


def initialisms(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Rewrite fixed initialisms and compass sequences to dotted form (Req 8.3).

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text (unused).

    Returns:
        Candidate edits.
    """
    del slots
    s = text.text
    edits: list[Edit] = []
    for m in _scan(_LETTERS_WITH_DOTS, s):
        letters = m.group().replace(".", "")
        types = _NAMED_INITIALISMS.get(letters)
        if types is None and _COMPASS_LETTERS.issuperset(letters):
            types = ("se:compass",)
        if types is None:
            continue
        if not _ends_cleanly(s, m):
            continue
        edits.append(_wrap(m, types, text="".join(f"{c}." for c in letters)))
    return edits


def abbreviations(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Mark up English abbreviations, months and numbered references (Req 8.4, 8.5).

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text (unused).

    Returns:
        Candidate Abbr_Wrap edits.
    """
    del slots
    s = text.text
    edits = [_wrap(m) for m in _scan(_PLAIN_ABBREVIATIONS, s)]
    for m in _scan(_NUMBERED, s):
        space = SPACE_RUN.match(s, m.end())
        if space and s[space.end() : space.end() + 1].isdecimal():
            edits.append(_wrap(m))
    edits += [_wrap(m, lang="la") for m in _scan(_INST, s)]
    edits += [_wrap(m, _INITIALISM) for m in _scan(_LATIN_INITIALISMS, s)]
    for m in _scan(_PH_D, s):
        if _ends_cleanly(s, m):
            edits.append(_wrap(m, _NAME_TITLE, text="Ph. D."))
    edits += [_wrap(m, ("z3998:given-name",)) for m in _scan(_GIVEN_NAMES, s)]
    edits += [_wrap(m, _INITIALISM) for m in _scan(_DIMENSIONS, s) if boundary_after(s, m.end())]
    return sorted(edits, key=_start)


def measurements(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Mark up imperial units, ``mph`` and ``hp`` after a number (Req 7.2 to 7.4, 7.6, 7.7).

    The edit spans the gap between number and unit up to the end of the unit; the number stays
    outside. The shared ``metric`` step is registered after this one.

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text (unused).

    Returns:
        Candidate edits, left to right.
    """
    del slots
    s = text.text
    edits: list[Edit] = []
    for m in _IMPERIAL.finditer(s):
        unit, dot = m["unit"], m["dot"]
        if unit == "in":
            if not dot or _AFTER_NO_OR_NUMBER.search(s, 0, m.start()):
                continue
        elif not dot and not _clean_end(s, m.end("unit")):
            continue
        start = m.start("space") if m["space"] else m.start("unit")
        if _same_node(text, start, m.end()):
            edits.append(Edit(start, m.end(), (Piece(_NBSP, None, (), None), _abbr(f"{unit}."))))
    for m in _SPEED.finditer(s):
        unit = m["unit"]
        dotted = "." in unit
        end = m.end() if dotted else m.end("unit")
        if not (dotted and m["dot"]) and not _clean_end(s, end):
            continue
        start = m.start("space") if m["space"] else m.start("unit")
        if _same_node(text, start, end):
            name = "hp" if unit[0] in "hH" else "mph"
            edits.append(Edit(start, end, (Piece(_NBSP, None, (), None), _abbr(name))))
    return sorted(edits, key=_start)


def _sentence_end(text: str, end: int) -> bool:
    """Tell whether a sentence ends at ``end``: end of text, a closing quote then end, or a Space_Run and a capital."""
    if text[end:] in {"", "\u201d", "\u2019"}:
        return True
    space = SPACE_RUN.match(text, end)
    return bool(space) and space.end() < len(text) and is_upper(text[space.end()])


def time_era(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Mark up ``a.m.``/``p.m.``, ``TV``, eras, ``s.``/``d.`` and book formats (Req 8.6).

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text (unused).

    Returns:
        Candidate edits, left to right.
    """
    del slots
    s = text.text
    edits: list[Edit] = []
    edits.extend(
        Edit(m.start(), m.end(), (_abbr(f"{m.group()[0]}.m."),))
        for m in _scan(_STANDALONE_TIME, s)
        if not _AFTER_NUMBER.search(s, 0, m.start())
    )
    for m in _scan(_TIME, s):
        unit = m["unit"]
        if not unit.endswith(".") and not _clean_end(s, m.end()):
            continue
        start = m.start("space") if m["space"] else m.start("unit")
        if _same_node(text, start, m.end()):
            edits.append(Edit(start, m.end(), (Piece(" ", None, (), None), _abbr(f"{unit[0].lower()}.m."))))
    edits.extend(
        _wrap(m, _INITIALISM, text="TV") for m in _scan(_TV, s) if m.group().endswith(".") or _clean_end(s, m.end())
    )
    for m in _scan(_ERA, s):
        dotted = m.group().endswith(".")
        if not dotted and not _clean_end(s, m.end()):
            continue
        pieces = [_abbr(m.group().replace(".", ""), _ERA_TYPES)]
        if dotted and _sentence_end(s, m.end()):
            pieces.append(Piece(".", None, (), None))
        edits.append(Edit(m.start(), m.end(), tuple(pieces)))
    edits += [_wrap(m) for m in _SHILLINGS_PENCE.finditer(s)]
    edits += [_wrap(m) for m in _scan(_BOOK_FORMAT, s) if boundary_after(s, m.end())]
    return sorted(edits, key=_start)


def roman_numerals(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Mark up upper and lowercase Roman numerals, keeping an ordinal suffix outside (Req 8.7, 8.8).

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text (unused).

    Returns:
        Candidate Roman_Wrap edits, in text order.
    """
    del slots
    s = text.text
    edits: list[Edit] = []
    for token in _ROMAN_WORD.finditer(s):
        word = token.group()
        if not boundary_before(s, token.start()) or not _clean_end(s, token.end()):
            continue
        if word.islower():
            numeral = word
            valid = bool(ROMAN.fullmatch(word.upper()))
        else:
            m = _ROMAN_UPPER.fullmatch(word)
            numeral = m.group(1) if m else ""
            valid = bool(m) and bool(ROMAN.fullmatch(numeral))
        if not valid or numeral.lower() in _ROMAN_EXCLUDED:
            continue
        if len(numeral) == 1 and (numeral not in "VXvxi" or s.startswith(_OBSCURED, token.end())):
            continue
        end = token.start() + len(numeral)
        edits.append(Edit(token.start(), end, (Piece(numeral, "span", _ROMAN_TYPE, None),)))
    return edits


register_semantics("en", (name_titles, initialisms, abbreviations, measurements, time_era, metric, roman_numerals))
