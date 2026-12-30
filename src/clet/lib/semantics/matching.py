# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Boundary, whitespace, uppercase and Roman numeral helpers shared by every semantic rule."""

from __future__ import annotations

import re
import unicodedata

# XML_Whitespace plus NBSP and NNBSP (the Space_Run of the glossary).
SPACE_RUN = re.compile(r"[ \t\r\n\u00a0\u202f]+")

# Characters after a Match that block it unless a rule says otherwise (Req 4.4).
BLOCKING_FOLLOW = "'\u2019-\u2011"

# Canonical subtractive Roman numerals 1 to 4999; the lookahead rejects the empty string.
ROMAN = re.compile(r"(?=[IVXLCDM])M{0,4}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")


def _is_word_char(char: str) -> bool:
    """Tell whether a character is a letter or a decimal digit."""
    category = unicodedata.category(char)
    return category[0] == "L" or category == "Nd"


def boundary_before(text: str, i: int) -> bool:
    """Tell whether index ``i`` has a Word_Boundary_Before.

    Args:
        text: The Block_Text (the sentinel characters are not word characters).
        i: Index of the first character of a candidate Match.

    Returns:
        True at the start of the text or after a character that is neither a letter nor a digit.
    """
    return i <= 0 or not _is_word_char(text[i - 1])


def boundary_after(text: str, i: int) -> bool:
    """Tell whether index ``i`` has a Word_Boundary_After.

    Args:
        text: The Block_Text.
        i: Index just past the last character of a candidate Match.

    Returns:
        True at the end of the text or before a character that is neither a letter nor a digit.
    """
    return i >= len(text) or not _is_word_char(text[i])


def is_upper(char: str) -> bool:
    """Tell whether a character is an uppercase letter (Unicode category Lu).

    Args:
        char: A single character.

    Returns:
        True for category Lu.
    """
    return unicodedata.category(char) == "Lu"
