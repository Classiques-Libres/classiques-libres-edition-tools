# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests that the ``interactive-replace`` locale entries are complete and consistent in en and fr."""

import re
from pathlib import Path
from string import Formatter
from types import ModuleType

import pytest
from helpers import locale_table

from clet.commands import interactive_replace
from clet.lib import interactive_replacer

MODULES = [interactive_replace, interactive_replacer]
ANSWER_LETTERS = "ynarq"


def _placeholders(text: str) -> set[str]:
    """Return the field names used in a format string."""
    return {name for _, name, _, _ in Formatter().parse(text) if name is not None}


def _used_keys(module: ModuleType) -> set[str]:
    """Return the literal keys passed to ``_()`` in a module's source."""
    source = Path(str(module.__file__)).read_text(encoding="utf-8")
    return set(re.findall(r"\b_\(\s*\"([^\"]+)\"", source))


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_keys_and_placeholders_match(module: ModuleType) -> None:
    """Every key used exists in en and fr with the same placeholder names; the two tables have the same keys."""
    ns = module.__name__
    en, fr = locale_table("en")[ns], locale_table("fr")[ns]
    used = _used_keys(module)
    assert used
    assert used <= en.keys()
    assert used <= fr.keys()
    assert en.keys() == fr.keys()
    for key in en:
        assert _placeholders(en[key]) == _placeholders(fr[key]), key


@pytest.mark.parametrize("lang", ["en", "fr"])
@pytest.mark.parametrize("key", ["prompt", "invalid-answer"])
def test_answer_letters_listed(lang: str, key: str) -> None:
    """The prompt and the invalid-answer message name all five answers."""
    text = locale_table(lang)[interactive_replacer.__name__][key]
    for letter in ANSWER_LETTERS:
        assert re.search(rf"\b{letter}\b", text), (lang, key, letter)
