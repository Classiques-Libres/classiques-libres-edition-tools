# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""The metric measurement step shared by the French and English Rule_Sets (Req 7.1, 7.6, 7.7).

Adapted from the measurement rules of Standard Ebooks tools (``se/formatting.py``, ``semanticate``).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from clet.lib.semantics.edits import Edit, Piece
from clet.lib.semantics.matching import BLOCKING_FOLLOW, SPACE_RUN, boundary_after

if TYPE_CHECKING:
    from collections.abc import Sequence

    from clet.lib.typographer import Slot
    from clet.lib.typography.tracked import TrackedText

_NBSP = "\u00a0"
_METRIC = re.compile(rf"(?<!\d)\d+({SPACE_RUN.pattern})?(mm|cm|km|mg|cg|kg|ml|cl)")


def metric(text: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
    """Find metric measurements: digits, an optional Space_Run and a unit.

    The edit spans the Space_Run (or the empty gap after the digits) up to the end of the unit and
    replaces it by one NBSP and an ``abbr`` holding the unit. The digits stay outside the edit.

    Args:
        text: The Block_Text.
        slots: The text nodes of the Block_Text (unused here).

    Returns:
        The candidate edits, left to right. The driver checks language and eligibility.
    """
    edits: list[Edit] = []
    for m in _METRIC.finditer(text.text):
        unit_start, unit_end = m.span(2)
        following = text.text[unit_end : unit_end + 1]
        if not boundary_after(text.text, unit_end) or (following and following in BLOCKING_FOLLOW):
            continue
        start = m.start(1) if m.group(1) else unit_start
        owner = text.meta[start - 1].owner
        if any(meta.owner != owner for meta in text.meta[start:unit_end]):
            continue
        edits.append(Edit(start, unit_end, (Piece(_NBSP, None, (), None), Piece(m.group(2), "abbr", (), None))))
    return edits
