# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Locale consistency tests for the typogrify command and its library modules."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

_MODULES = {
    "clet.commands.typogrify": "commands/typogrify.py",
    "clet.lib.typographer": "lib/typographer.py",
}
_NEW_FILES = [*_MODULES.values(), "lib/typography/tracked.py"]
# Only single-argument calls: `_("key", "other.domain")` borrows a key from another domain.
_KEY = re.compile(r"\b_\(\s*\"([^\"]+)\"\s*\)")
_PLACEHOLDER = re.compile(r"\{(\w+)")


def _section(root: Path, locale: str, domain: str) -> dict[str, str]:
    """Return the translations of one domain in one locale."""
    data = json.loads((root / "src/clet/locales" / f"{locale}.json").read_text(encoding="utf-8"))
    return data[domain]


@pytest.mark.parametrize(("domain", "module"), _MODULES.items())
def test_used_keys_exist_in_both_locales_with_same_placeholders(project_root: Path, domain: str, module: str) -> None:
    """Every key used by the module exists in en and fr with identical placeholders."""
    source = (project_root / "src/clet" / module).read_text(encoding="utf-8")
    used = set(_KEY.findall(source))
    assert used
    en, fr = _section(project_root, "en", domain), _section(project_root, "fr", domain)
    assert used <= en.keys()
    assert used <= fr.keys()
    for key in used:
        assert set(_PLACEHOLDER.findall(en[key])) == set(_PLACEHOLDER.findall(fr[key])), key


@pytest.mark.parametrize("domain", _MODULES)
def test_locales_define_the_same_keys(project_root: Path, domain: str) -> None:
    """The en and fr sections of the domain have exactly the same keys."""
    assert _section(project_root, "en", domain).keys() == _section(project_root, "fr", domain).keys()


@pytest.mark.parametrize("module", _NEW_FILES)
def test_no_print_calls(project_root: Path, module: str) -> None:
    """The new modules log instead of printing."""
    source = (project_root / "src/clet" / module).read_text(encoding="utf-8")
    assert not re.search(r"(?<![\w.])print\(", source)
