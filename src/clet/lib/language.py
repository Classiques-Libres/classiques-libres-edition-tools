# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Language tag validation and primary subtag extraction.

Notes:
-----
This module implements a subset of the syntax defined in `RFC 5646`_,
"BCP 47: Tags for Identifying Languages".

.. _`RFC 5646`:
   https://www.rfc-editor.org/info/rfc5646/
"""

from __future__ import annotations

import re

_MAX_LENGTH = 35
_LANGUAGE_TAG_RE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]+)*")


def is_valid_language_tag(tag: str) -> bool:
    """Check that a string is a well-formed language tag.

    A tag is 2 to 35 ASCII letters, digits and hyphens, starting with a
    primary subtag of 2 or 3 letters.

    Args:
        tag: The candidate tag, e.g. ``fr`` or ``en-GB``.

    Returns:
        True if the tag is well formed.
    """
    return len(tag) <= _MAX_LENGTH and _LANGUAGE_TAG_RE.fullmatch(tag) is not None


def primary_subtag(tag: str) -> str:
    """Return the lowercase primary subtag of a language tag.

    Args:
        tag: A language tag, e.g. ``fr-CA``.

    Returns:
        The primary subtag in lowercase, e.g. ``fr``.
    """
    return tag.partition("-")[0].lower()
