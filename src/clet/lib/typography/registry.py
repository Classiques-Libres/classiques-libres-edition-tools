# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Single lookup of the typography function for a book language."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from clet.lib.language import primary_subtag
from clet.lib.typography import english, french

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

_REGISTRY: dict[str, Callable[[str], str]] = {"fr": french.typogrify, "en": english.typogrify}
_warned: set[str] = set()


def apply_typography(language_tag: str, text: str) -> str:
    """Apply the typography rules of a language to a string.

    Args:
        language_tag: A language tag such as ``fr`` or ``en-GB``.
        text: Plain text (not markup).

    Returns:
        The typographed text, or ``text`` unchanged if the language has no rules
        (logged once per language at info level).
    """
    subtag = primary_subtag(language_tag)
    rules = _REGISTRY.get(subtag)
    if rules is None:
        if subtag not in _warned:
            _warned.add(subtag)
            logger.info("No typography rules for language %r; text left unchanged", language_tag)
        return text
    return rules(text)
