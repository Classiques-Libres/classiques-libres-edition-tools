# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Formatting entry points for the ``clean`` command.

Notes:
-----
``format_text`` dispatches on the file suffix: CSS goes to ``clet.lib.css_formatter``, markup to ``format_markup``
(``clet.lib.markup`` parsing and normalization, then ``clet.lib.markup_writer`` serialization).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from clet.lib.css_formatter import format_css
from clet.lib.markup import normalize_tree, parse_markup
from clet.lib.markup_writer import format_tree

if TYPE_CHECKING:
    from pathlib import Path, PurePath


def format_markup(text: str, *, path: PurePath) -> str:
    """Format XML or XHTML markup.

    Args:
        text: The file text.
        path: The file path; the suffix (any case) selects the XHTML or SVG specifics.

    Returns:
        The Formatted_Output: XML declaration, one node per line (mixed content on one line), one final LF.

    Raises:
        CleanError: If the markup cannot be parsed or formatted.
    """
    tree = parse_markup(path, text)
    normalize_tree(tree, path)
    return format_tree(tree, path=path)


def format_text(path: Path, text: str) -> str:
    """Format a file's text according to its suffix.

    Args:
        path: The file path.
        text: The file text.

    Returns:
        The Formatted_Output.

    Raises:
        CleanError: If the text cannot be formatted.
    """
    if path.suffix.lower() == ".css":
        return format_css(text, path=str(path))
    return format_markup(text, path=path)
