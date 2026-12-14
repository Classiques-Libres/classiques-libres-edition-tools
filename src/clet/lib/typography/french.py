# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""French typography: guillemets, non-breaking spaces, dash, ellipsis, apostrophe."""

from __future__ import annotations

import re

from clet.lib.typography.typography_registry import register_typography

_NBSP = "\u00a0"
_PAIR_RE = re.compile(r'"([^"]*)"')
_OPEN_RE = re.compile(f"«[ {_NBSP}]*")
_CLOSE_RE = re.compile(f"[ {_NBSP}]*»")
_DASH_RE = re.compile(r"(?<=\w) +- +(?=\w)|(?<=\w) *-- *(?=\w)")
_APOSTROPHE_RE = re.compile(r"(?<=[^\W\d_])'(?=[^\W\d_])")
# A high mark gets a no-break space only after a non-space and before whitespace, end or a closing mark.
# This leaves ``http://``, ``12:30`` and ``?!`` alone.
_MARK_RE = re.compile(rf"(?<=[^\s:;!?])[ {_NBSP}]?([:;!?])(?=\s|$|[»)\]])")


@register_typography("fr")
def typogrify(text: str) -> str:
    """Apply French typography to a string.

    Args:
        text: Plain text (not markup).

    Returns:
        The text with French typography applied. Applying it again is a no-op.
    """
    text = _PAIR_RE.sub("«\\1»", text)
    text = _OPEN_RE.sub(f"«{_NBSP}", text)
    text = _CLOSE_RE.sub(f"{_NBSP}»", text)
    text = _DASH_RE.sub("—", text)
    text = text.replace("...", "…")
    text = _APOSTROPHE_RE.sub("\u2019", text)
    return _MARK_RE.sub(lambda m: _NBSP + m[1], text)
