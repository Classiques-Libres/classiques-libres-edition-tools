# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""French typography: spaces, quotes, dashes, ordinals, abbreviations and ligatures.

The rules run in place on a :class:`TrackedText`, in the fixed order of the design table, so
that later steps (spaces) see the characters written by earlier ones (quotes, dashes).
"""

from __future__ import annotations

import itertools
import re

from clet.lib.typography.tracked import SUP_END, SUP_START, TrackedText
from clet.lib.typography.typography_registry import register_typography

_NBSP = "\u00a0"
_NNBSP = "\u202f"
_SPACE = r" \t\r\n\u00a0\u202f\u2009"  # Space_Run characters (regex class body)
_SR = f"[{_SPACE}]+"  # Space_Run
_L = r"[^\W\d_]"  # letter
_LD = r"[^\W_]"  # letter or digit
_PRE = r"(?:[^\W_]|[»)\]…”])"  # letter, digit, ``»``, ``)``, ``]``, ``…`` or ``”``
_NOT_SPACE = f"[^{_SPACE}]"
_PUNCT = r"[.,;:!?…)»]"

_ETC = re.compile(rf"(?<!{_L})etc(?:\.\.\.\.|\. …|\.\.\.|…|\.)(?!{_L})")
_ELLIPSIS = re.compile(r"(?<!\.)\.\.\.(?!\.)")
_STRAIGHT = re.compile('"')
_AFTER_OPEN = re.compile(f"(?<=“){_SR}")
_BEFORE_CLOSE = re.compile(f"{_SR}(?=”)")
_APOSTROPHE = re.compile(rf"(?<={_L})'(?={_L})")
_DIALOGUE = re.compile(rf"(?<![^\x01])([{_SPACE}]*)(?:---|--|-(?!\d)|[\u2013—―])(?:{_SR})?")
_INCISE = re.compile(
    rf"(?:{_SR}|(?<={_L})|(?<=«))(?:---|--)(?:{_SR}|(?={_L})|(?=[.,;:!?…)»\x00\x01])|\Z)"
    rf"|(?:{_SR}|(?<=«))-(?:{_SR}|(?=»))"
    rf"|(?:{_SR}|(?<=«))\u2013(?:{_SR}|(?=[.,;:!?…)»\x00\x01])|\Z)"
)
_CLOSING_AHEAD = re.compile(rf"[{_SPACE}]*(?:{_PUNCT}|\Z)")
_ORD_RE = re.compile(rf"(?<!{_LD})(\d+)(?:ère|ere|re)(?!{_L})")
_ORD_ER = re.compile(rf"(?<!{_LD})(\d+)er(?!{_L})")
_ORD_IER = re.compile(rf"(?<!{_LD})Ier(?!{_LD})")
_ORD_E = re.compile(rf"(?<!{_LD})(\d+|[IVXLCDM]{{2,}})(?:ième|ieme|ème|eme|e)(?!{_L})")
_NUMERO = re.compile(rf"([Nn])[°º](?:{_SR})?(?=\d)")
_MR = re.compile(rf"(?<!{_LD})Mr\.?(?={_SR})")
_TITLE = re.compile(rf"(?<!{_LD})(Mme|Mlle|Mgr|Dr)\.(?={_SR}({_L}))")
_EX_AEQUO = re.compile(rf"(?<!{_L})(ex)({_SR})(aequo)(?!{_L})", re.IGNORECASE)
_WORD = re.compile(f"{_L}+")
_LIGATURE = re.compile("([oa])e", re.IGNORECASE)
_MARKS_GAP = re.compile(rf"(?<=[!?]){_SR}(?=[!?])")
_BEFORE_MARK = re.compile(rf"(?<=[^ \t\r\n]){_SR}(?=[;!?])")
_MARK_AFTER_WORD = re.compile(rf"(?<={_PRE})([;!?])")
_BEFORE_COLON = re.compile(rf"(?<=[^ \t\r\n]){_SR}(?=:)")
_COLON = re.compile(rf"(?<={_PRE}):")
_OPEN_GUILLEMET = re.compile(rf"«(?:{_SR})?(?={_NOT_SPACE})")
_CLOSE_GUILLEMET = re.compile(rf"(?<={_NOT_SPACE})(?:{_SR})?»")
_BEFORE_COMMA = re.compile(rf"(?<={_LD}){_SR}(?=[,.])")
_BEFORE_ELLIPSIS = re.compile(rf"(?<={_L}){_SR}(?=…)")

LIGATURES = frozenset(
    {
        "oeuvre",
        "oeuvres",
        "oeil",
        "oeillet",
        "oeillets",
        "coeur",
        "coeurs",
        "choeur",
        "choeurs",
        "soeur",
        "soeurs",
        "boeuf",
        "boeufs",
        "oeuf",
        "oeufs",
        "noeud",
        "noeuds",
        "voeu",
        "voeux",
        "moeurs",
        "manoeuvre",
        "manoeuvres",
    }
)


def _ligate(word: str) -> str:
    """Replace each ``oe``/``ae`` of a word by ``œ``/``æ``, keeping the case of the first letter.

    Args:
        word: A word (maximal run of letters).

    Returns:
        The word with its ligatures.
    """
    table = {"o": "œ", "O": "Œ", "a": "æ", "A": "Æ"}
    return _LIGATURE.sub(lambda m: table[m[1]], word)


def _nested_quotes(text: TrackedText) -> dict[int, str]:
    """Map the straight quotes inside outermost ``« »`` pairs (even count only) to ``“`` / ``”``."""
    out: dict[int, str] = {}
    stack: list[int] = []
    for i, (char, meta) in enumerate(zip(text.text, text.meta, strict=True)):
        if meta.lang != text.active:
            continue
        if char == "«":
            stack.append(i)
        elif char == "»" and stack:
            start = stack.pop()
            if stack:
                continue
            inside = [j for j in range(start + 1, i) if text.text[j] == '"' and text.meta[j].lang == text.active]
            if len(inside) % 2 == 0:
                out.update({j: "“" if k % 2 == 0 else "”" for k, j in enumerate(inside)})
    return out


def _incise(text: TrackedText) -> None:
    """Rewrite incise dashes, numbering them from 1 in the Block_Text."""
    source = text.text
    count = itertools.count(1)

    def repl(m: re.Match[str]) -> str:
        n = next(count)
        before_punct = _CLOSING_AHEAD.match(source, m.end()) is not None
        if before_punct:
            return f"{_NBSP}\u2013"
        return f"{_NBSP}\u2013 " if n % 2 == 0 else f" \u2013{_NBSP}"

    text.sub(_INCISE, repl)


def _colon(m: re.Match[str]) -> str:
    """Return the colon with its NBSP, except between two digits."""
    i = m.start()
    source = m.string
    if source[i - 1].isdigit() and source[i + 1 : i + 2].isdigit():
        return ":"
    return f"{_NBSP}:"


def _title(m: re.Match[str]) -> str:
    """Drop the period of a title abbreviation before a capitalized word."""
    return m[1] if m[2].isupper() else m[0]


@register_typography("fr")
def typogrify(text: TrackedText, *, quotes: bool = True, elements: bool = True, paragraph: bool = False) -> bool:
    """Apply the French rules in place.

    Args:
        text: The Block_Text; ``text.active`` is the key of this Rule_Set.
        quotes: Convert straight double quotes and apostrophes (False for ``--no-quotes``).
        elements: Allow rules that insert elements (``sup``).
        paragraph: The Block_Text is a ``p``, so a leading dash is a dialogue dash.

    Returns:
        True when the straight double quotes are odd in number (and were left unchanged).
    """
    # Ellipsis first: it can create the ``etc. …`` that _ETC collapses (``etc. ...``), so the
    # reverse order is not idempotent.
    text.sub(_ELLIPSIS, "…")
    text.sub(_ETC, "etc.")
    odd = quotes and text.count('"') % 2 == 1
    if quotes and not odd:
        nested = _nested_quotes(text)
        text.sub(_STRAIGHT, lambda m: nested.get(m.start(), m[0]))
        text.sub(_AFTER_OPEN, "")
        text.sub(_BEFORE_CLOSE, "")
        guillemets = itertools.cycle("«»")
        text.sub(_STRAIGHT, lambda _m: next(guillemets))
    if quotes:
        text.sub(_APOSTROPHE, "\u2019")
    if paragraph:
        text.sub(_DIALOGUE, f"\\1—{_NBSP}")
    _incise(text)
    if elements:
        text.sub(_ORD_RE, f"\\1{SUP_START}re{SUP_END}", one_node=True)
        text.sub(_ORD_ER, f"\\1{SUP_START}er{SUP_END}", one_node=True)
        text.sub(_ORD_IER, f"I{SUP_START}er{SUP_END}", one_node=True)
        text.sub(_ORD_E, f"\\1{SUP_START}e{SUP_END}", one_node=True)
        text.sub(_NUMERO, f"\\1{SUP_START}o{SUP_END}{_NBSP}", one_node=True)
    text.sub(_TITLE, _title)
    text.sub(_EX_AEQUO, lambda m: m[1] + m[2] + _ligate(m[3]))
    text.sub(_WORD, lambda m: _ligate(m[0]) if m[0].casefold() in LIGATURES else m[0])
    text.sub(_MARKS_GAP, "")
    text.sub(_BEFORE_MARK, _NNBSP)
    text.sub(_MARK_AFTER_WORD, f"{_NNBSP}\\1")
    text.sub(_BEFORE_COLON, _NBSP)
    text.sub(_COLON, _colon)
    text.sub(_OPEN_GUILLEMET, f"«{_NNBSP}")
    text.sub(_CLOSE_GUILLEMET, f"{_NNBSP}»")
    # After the space steps, which may add the Space_Run after ``Mr`` (``Mr;``, ``Mr»``), and
    # before step 22, which would drop it before ``,`` (needed for idempotence).
    text.sub(_MR, "M.")
    text.sub(_BEFORE_COMMA, "")
    text.sub(_BEFORE_ELLIPSIS, "")
    return odd
