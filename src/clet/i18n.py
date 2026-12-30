# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""I18n Translation Class."""

import functools
import importlib.resources
import json
import locale
from collections.abc import Callable
from typing import Any

DEFAULT_LOCALE: str = "en"
LOCALES_PACKAGE: str = "clet.locales"
MISSING_TRANSLATION: str = "/!\\ Missing Translation"


@functools.cache
def translation_table(lang: str) -> dict[str, Any]:
    """Load the JSON translation table of ``lang`` (a resolved language, see ``_resolve``), once."""
    with importlib.resources.open_text(LOCALES_PACKAGE, f"{lang}.json") as file:
        return json.load(file)


def _resolve(lang: str) -> str:
    """Return ``lang`` if a locale file exists for it, else the default locale."""
    return lang if importlib.resources.is_resource(LOCALES_PACKAGE, f"{lang}.json") else DEFAULT_LOCALE


@functools.cache
def system_language() -> str:
    """Return the resolved language of the system locale, read once on the first lookup.

    Tests pin the language by monkeypatching this module attribute (lookups read it at call time).
    """
    language = locale.getlocale()[0]
    return _resolve(language[:2] if language else DEFAULT_LOCALE)


class I18n:
    """I18n Translation Class."""

    def __init__(self, ns: str | None, lang: str | None):
        """Fix the namespace and language; nothing is resolved or loaded before the first lookup.

        Args:
            ns: Default namespace (top-level section of the locale file), or None for top-level keys.
            lang: Language code, or None for the system locale.
        """
        self._ns = ns
        self._lang = lang

    def gettranslation(self, key: str, ns: str | None = None, lang: str | None = None) -> str:
        """Get translation, falling back to the default locale, then a marker.

        Args:
            key: Translation key.
            ns: Namespace for this call only; defaults to the constructor one.
            lang: Language for this call only; defaults to the constructor one.

        Returns:
            The translated text, or ``MISSING_TRANSLATION``.
        """
        ns = self._ns if ns is None else ns
        lang = self._lang if lang is None else lang
        first = system_language() if lang is None else _resolve(lang)
        # The default locale is only loaded when the first lookup misses.
        for candidate in (first, DEFAULT_LOCALE):
            try:
                table = translation_table(candidate)
                return table[key] if ns is None else table[ns][key]
            except KeyError:
                pass
        return MISSING_TRANSLATION


def translator(ns: str | None) -> Callable[..., str]:
    """Return the ``_`` lookup of a module: ``gettranslation`` bound to ``ns`` and the system language.

    Args:
        ns: Default namespace, usually the module's ``__name__``; None for top-level keys.

    Returns:
        A ``(key, ns=None, lang=None) -> str`` callable, see ``I18n.gettranslation``.
    """
    return I18n(ns, None).gettranslation
