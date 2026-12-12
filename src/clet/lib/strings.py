# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Book-language template strings, independent of the CLI locale layer."""

from __future__ import annotations

import json
import logging
from importlib import resources

from clet.lib.language import primary_subtag

logger = logging.getLogger(__name__)

_STRINGS = resources.files("clet") / "data" / "templates" / "strings"


def load_strings(language_tag: str) -> dict[str, str]:
    """Load the strings written into a book for a language.

    English strings are the base; ``strings/<primary>.json`` overrides them
    key by key. Keys missing from the language file fall back to English.

    Args:
        language_tag: The book language tag, e.g. ``fr`` or ``fr-CA``.

    Returns:
        A mapping from string key to text.
    """
    strings: dict[str, str] = json.loads((_STRINGS / "en.json").read_text(encoding="utf-8"))
    primary = primary_subtag(language_tag)
    if primary == "en":
        return strings
    path = _STRINGS / f"{primary}.json"
    if primary.isalpha() and path.is_file():
        strings.update(json.loads(path.read_text(encoding="utf-8")))
    else:
        logger.info("No strings for language '%s'; using English.", language_tag)
    return strings
