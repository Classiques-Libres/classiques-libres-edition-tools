# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Discover, register, and apply language-specific typography."""

from __future__ import annotations

import logging
from functools import cache
from typing import TYPE_CHECKING, Protocol

from clet.lib import typography
from clet.lib.language import primary_subtag
from clet.lib.typography.tracked import TrackedText
from clet.lib.xml_io import XML_WHITESPACE
from clet.plugins import import_submodules

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)


class Rules(Protocol):
    """A language Rule_Set applied in place to a :class:`TrackedText`."""

    def __call__(self, text: TrackedText, *, quotes: bool, elements: bool, paragraph: bool) -> bool:
        """Apply the rules.

        Args:
            text: The text to edit in place; ``text.active`` is the language key.
            quotes: Whether to convert straight quotes.
            elements: Whether the text may span inline elements.
            paragraph: Whether the text is a whole paragraph.

        Returns:
            True when the straight quotes of the text are odd in number.
        """
        ...


_REGISTRY: dict[str, Rules] = {}
_warned: set[str] = set()


def register_typography(language: str) -> Callable[[Rules], Rules]:
    """Register typography rules for a language's primary subtag.

    Args:
        language: Unique primary language subtag.

    Returns:
        A decorator registering the Rule_Set.

    Raises:
        ValueError: If the language is already registered.
    """

    def register(typogrify: Rules) -> Rules:
        if language in _REGISTRY:
            raise ValueError(f"Duplicate typography: {language}")
        _REGISTRY[language] = typogrify
        return typogrify

    return register


@cache
def _load_typography() -> None:
    """Import typography modules so their decorators register them."""
    import_submodules(typography.__name__, lambda name: not name.endswith("_registry"))


def rule_key(language_tag: str | None) -> str | None:
    """Return the registry key for a language tag.

    Args:
        language_tag: A language tag such as ``fr`` or ``EN-gb``, or None.

    Returns:
        The lowercase primary subtag if it has a Rule_Set, else None (also for blank tags).
    """
    _load_typography()
    tag = (language_tag or "").strip(XML_WHITESPACE)
    if not tag:
        return None
    subtag = primary_subtag(tag)
    return subtag if subtag in _REGISTRY else None


def rules_for(key: str) -> Rules:
    """Return the Rule_Set registered under a key.

    Args:
        key: A key returned by :func:`rule_key`.

    Returns:
        The Rule_Set.
    """
    _load_typography()
    return _REGISTRY[key]


def apply_typography(language_tag: str, text: str) -> str:
    """Apply the typography rules of a language to a string.

    Args:
        language_tag: A language tag such as ``fr`` or ``en-GB``.
        text: Plain text (not markup).

    Returns:
        The typographed text, or ``text`` unchanged if the language has no rules
        (logged once per language at info level).
    """
    key = rule_key(language_tag)
    if key is None:
        subtag = primary_subtag(language_tag)
        if subtag not in _warned:
            _warned.add(subtag)
            logger.info("No typography rules for language %r; text left unchanged", language_tag)
        return text
    tracked = TrackedText.from_string(text, key)
    rules_for(key)(tracked, quotes=True, elements=False, paragraph=False)
    return tracked.text
