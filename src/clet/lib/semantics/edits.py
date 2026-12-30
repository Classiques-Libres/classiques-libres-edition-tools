# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Structured edits produced by semantic rules and applied once by the Semanticator."""

from __future__ import annotations

from typing import NamedTuple


class Piece(NamedTuple):
    """One run of a replacement: plain text or an inserted element.

    Attributes:
        text: Characters of this piece.
        tag: ``None`` for plain text staying in the node, else ``"abbr"`` or ``"span"``.
        epub_type: ``epub:type`` tokens of an inserted element, already in clean order.
        xml_lang: ``xml:lang`` of an inserted element, or ``None``.
    """

    text: str
    tag: str | None
    epub_type: tuple[str, ...]
    xml_lang: str | None


class Edit(NamedTuple):
    """Replacement of the Block_Text range ``[start, end)`` by ``pieces``.

    Attributes:
        start: Index in the Block_Text, inclusive.
        end: Index in the Block_Text, exclusive.
        pieces: Replacement plain runs and elements, in order.
    """

    start: int
    end: int
    pieces: tuple[Piece, ...]
