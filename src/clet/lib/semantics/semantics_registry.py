# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Discover and register language-specific semantic Rule_Sets."""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING

from clet.lib import semantics
from clet.lib.language import primary_subtag
from clet.lib.xml_io import XML_WHITESPACE
from clet.plugins import import_submodules

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from clet.lib.semantics.edits import Edit
    from clet.lib.typographer import Slot
    from clet.lib.typography.tracked import TrackedText

type Step = Callable[[TrackedText, Sequence[Slot]], list[Edit]]

_REGISTRY: dict[str, tuple[Step, ...]] = {}


def register_semantics(language: str, steps: tuple[Step, ...]) -> None:
    """Register the ordered steps of a language's Rule_Set.

    Args:
        language: Unique primary language subtag.
        steps: The steps, in application order.

    Raises:
        ValueError: If the language is already registered.
    """
    if language in _REGISTRY:
        raise ValueError(f"Duplicate semantics: {language}")
    _REGISTRY[language] = steps


@cache
def _load_semantics() -> None:
    """Import semantics modules so their calls register them."""
    import_submodules(semantics.__name__, lambda name: not name.endswith("_registry"))


def rule_key(language_tag: str | None) -> str | None:
    """Return the registry key for a language tag.

    Args:
        language_tag: A language tag such as ``fr`` or ``EN-gb``, or None.

    Returns:
        The lowercase primary subtag if it has a Rule_Set, else None (also for blank tags).
    """
    _load_semantics()
    tag = (language_tag or "").strip(XML_WHITESPACE)
    if not tag:
        return None
    subtag = primary_subtag(tag)
    return subtag if subtag in _REGISTRY else None


def rules_for(key: str) -> tuple[Step, ...]:
    """Return the steps registered under a key.

    Args:
        key: A key returned by :func:`rule_key`.

    Returns:
        The steps, in application order.
    """
    _load_semantics()
    return _REGISTRY[key]
