# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Discover, register, and apply language-specific typography."""

from __future__ import annotations

import importlib
import logging
import pkgutil
from functools import cache
from typing import TYPE_CHECKING

from clet.lib import typography
from clet.lib.language import primary_subtag

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

type TypographyFunction = Callable[[str], str]

_REGISTRY: dict[str, TypographyFunction] = {}
_warned: set[str] = set()


def register_typography(language: str) -> Callable[[TypographyFunction], TypographyFunction]:
    """Register typography rules for a language's primary subtag.

    Args:
        language: Unique primary language subtag.

    Returns:
        A decorator registering the typography function.

    Raises:
        ValueError: If the language is already registered.
    """

    def register(typogrify: TypographyFunction) -> TypographyFunction:
        if language in _REGISTRY:
            raise ValueError(f"Duplicate typography: {language}")
        _REGISTRY[language] = typogrify
        return typogrify

    return register


@cache
def _load_typography() -> None:
    """Import typography modules so their decorators register them."""
    for module in pkgutil.iter_modules(typography.__path__, f"{typography.__name__}."):
        if not module.ispkg and not module.name.endswith("_registry"):
            importlib.import_module(module.name)


def apply_typography(language_tag: str, text: str) -> str:
    """Apply the typography rules of a language to a string.

    Args:
        language_tag: A language tag such as ``fr`` or ``en-GB``.
        text: Plain text (not markup).

    Returns:
        The typographed text, or ``text`` unchanged if the language has no rules
        (logged once per language at info level).
    """
    _load_typography()
    subtag = primary_subtag(language_tag)
    rules = _REGISTRY.get(subtag)
    if rules is None:
        if subtag not in _warned:
            _warned.add(subtag)
            logger.info("No typography rules for language %r; text left unchanged", language_tag)
        return text
    return rules(text)
