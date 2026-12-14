# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""English typography: a small subset adapted from Standard Ebooks typogrify.

Upstream: https://github.com/standardebooks/tools (``se.typography``).
"""

from __future__ import annotations

import re

from clet.lib.typography.typography_registry import register_typography

_NBSP = "\u00a0"
# A quote is "opening" at the start of text or after whitespace, an opening bracket or a dash.
_OPENING = r"(?<![^\s(\[\u2014\u2013])"
_DASH_RE = re.compile(r"(?<=\w) +- +(?=\w)|(?<=\w) *-- *(?=\w)")


@register_typography("en")
def typogrify(text: str) -> str:
    """Apply English typography to a string.

    Rules: ``--`` or `` - `` between words becomes an em dash, ``...`` an ellipsis,
    a space before ``&`` a non-breaking space, and straight quotes become curly.

    Args:
        text: Plain text (not markup).

    Returns:
        The text with English typography applied. Applying it again is a no-op.
    """
    text = _DASH_RE.sub("—", text)
    text = text.replace("...", "…")
    text = text.replace(" &", f"{_NBSP}&")
    text = re.sub(_OPENING + '"', "“", text).replace('"', "”")
    return re.sub(_OPENING + "'", "\u2018", text).replace("'", "\u2019")
