# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""I18n Translation Class."""

import importlib.resources
import json
import locale
from typing import Any

DEFAULT_LOCAL: str = "en"
LOCALES_PACKAGE: str = "clet.locales"
TRANSLATION_TABLES: dict[str, dict[str, Any]] = {}
MISSING_TRANSLATION: str = "/!\\ Missing Translation"


class I18n:
    """I18n Translation Class."""

    _lang: str | None = None
    _ns: str | None = None

    def __init__(self, ns: str | None, lang: str | None):
        """Constructor."""
        self._ns = ns
        self._lang = self._getlocale(lang)
        self._gettranslationtable(self._lang)

    def _getsystemlocale(self) -> str:
        """Gets the 2 letter language code from the system, or use default."""
        language = locale.getlocale()[0]
        return language[:2] if language else DEFAULT_LOCAL

    def _getlocale(self, lang: str | None = None) -> str:
        """Gets the 2 letter country code that will be used."""
        if lang is None:
            lang = self._lang if self._lang is not None else self._getsystemlocale()
        if lang in TRANSLATION_TABLES:
            return lang
        if importlib.resources.is_resource(LOCALES_PACKAGE, f"{lang}.json"):
            return lang
        else:
            return DEFAULT_LOCAL

    def _gettranslationtable(self, lang: str | None = None) -> dict[str, Any]:
        """Get JSON translation table."""
        if lang is None:
            lang = self._lang if self._lang is not None else self._getsystemlocale()
        if lang in TRANSLATION_TABLES:
            return TRANSLATION_TABLES[lang]
        if not importlib.resources.is_resource(LOCALES_PACKAGE, f"{lang}.json"):
            lang = DEFAULT_LOCAL
        with importlib.resources.open_text(LOCALES_PACKAGE, f"{lang}.json") as file:
            TRANSLATION_TABLES[lang] = json.load(file)
            return TRANSLATION_TABLES[lang]

    def gettranslation(self, key: str, ns: str | None = None, lang: str | None = None) -> str:
        """Get translation, falling back to the default locale, then a marker."""
        ns = self._ns if ns is None else ns
        # The default locale is only loaded when the first lookup misses.
        for candidate in (lang, DEFAULT_LOCAL):
            try:
                table = self._gettranslationtable(candidate)
                return table[key] if ns is None else table[ns][key]
            except KeyError:
                pass
        return MISSING_TRANSLATION
