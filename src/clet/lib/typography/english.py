# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""English typography: a small subset adapted from Standard Ebooks typogrify.

Upstream: https://github.com/standardebooks/tools (``se.typography``).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from clet.lib.typography.typography_registry import register_typography

if TYPE_CHECKING:
    from clet.lib.typography.tracked import TrackedText

_NBSP = "\u00a0"
# A quote is "opening" at the start of text or after whitespace, an opening bracket or a dash.
_OPENING = r"(?<![^\s(\[\u2014\u2013])"
_DASH_RE = re.compile(r"(?<=\w) +- +(?=\w)|(?<=\w) *-- *(?=\w)")
_ELLIPSIS_RE = re.compile(r"\.\.\.")
_AMPERSAND_RE = re.compile(r" &")
_OPEN_DOUBLE_RE = re.compile(_OPENING + '"')
_DOUBLE_RE = re.compile('"')
_OPEN_SINGLE_RE = re.compile(_OPENING + "'")
_SINGLE_RE = re.compile("'")


@register_typography("en")
def typogrify(text: TrackedText, *, quotes: bool = True, elements: bool = True, paragraph: bool = False) -> bool:
    """Apply English typography in place.

    Rules: ``--`` or `` - `` between words becomes an em dash, ``...`` an ellipsis,
    a space before ``&`` a non-breaking space, and straight quotes become curly
    (skipped when ``quotes`` is false). Applying it again is a no-op.

    Args:
        text: The tracked text to edit; ``text.active`` is ``en``.
        quotes: Whether to convert straight quotes.
        elements: Unused; English has no element-inserting rules.
        paragraph: Unused; English has no paragraph-start rules.

    Returns:
        Always False: English never reports odd quotes.
    """
    text.sub(_DASH_RE, "—")
    text.sub(_ELLIPSIS_RE, "…")
    text.sub(_AMPERSAND_RE, f"{_NBSP}&")
    if quotes:
        text.sub(_OPEN_DOUBLE_RE, "“")
        text.sub(_DOUBLE_RE, "”")
        text.sub(_OPEN_SINGLE_RE, "\u2018")
        text.sub(_SINGLE_RE, "\u2019")
    return False
