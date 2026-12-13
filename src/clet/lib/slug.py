# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Slug generation for project directory names and identifiers.

Notes:
-----
Applies NFKD (Normalization Form Compatibility Decomposition), a Unicode
normalization form that breaks characters down into their base components
and compatibility equivalents while ordering combining marks consistently.

Then drops combining marks and lowercases.
"""

from __future__ import annotations

import re
import unicodedata
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

# Letters that NFKD does not decompose into ASCII.
_TRANSLATION = str.maketrans(
    {
        "œ": "oe",
        "Œ": "oe",
        "æ": "ae",
        "Æ": "ae",
        "ß": "ss",
        "ø": "o",
        "Ø": "o",
        "đ": "d",
        "Đ": "d",
        "ł": "l",
        "Ł": "l",
    }
)
_NON_SLUG = re.compile(r"[^a-z0-9]+")


def slugify(name: str) -> str:
    """Build a slug from a name.

    Applies NFKD, drops combining marks, lowercases, replaces each run of
    characters outside ``a-z0-9`` with a single hyphen and strips hyphens.

    Args:
        name: The text to convert.

    Returns:
        A string matching ``^[a-z0-9]+(-[a-z0-9]+)*$``.

    Raises:
        ValueError: If no character of ``name`` maps to ``a-z`` or ``0-9``.
    """
    decomposed = unicodedata.normalize("NFKD", name.translate(_TRANSLATION))
    base = "".join(c for c in decomposed if not unicodedata.combining(c))
    slug = _NON_SLUG.sub("-", base.lower()).strip("-")
    if not slug:
        msg = f"no slug can be derived from {name!r}"
        raise ValueError(msg)
    return slug


def author_slug(authors: Sequence[str]) -> str:
    """Build the slug of several authors.

    Args:
        authors: Author names, in command-line order.

    Returns:
        The slug of each author joined with ``-``.

    Raises:
        ValueError: If any author has no slug.
    """
    return "-".join(slugify(author) for author in authors)
