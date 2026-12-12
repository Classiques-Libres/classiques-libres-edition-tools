# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for book-language strings loading."""

from __future__ import annotations

import json
import logging
import re
from importlib import resources
from typing import TYPE_CHECKING

from clet.lib import strings
from clet.lib.strings import load_strings

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_french_overrides_english() -> None:
    """French values win and the key set stays that of English."""
    en, fr = load_strings("en"), load_strings("fr-CA")
    assert fr["colophon-author-before"] == "par "
    assert en["colophon-author-before"] != fr["colophon-author-before"]
    assert set(fr) >= set(en)


def test_unknown_language_is_english_and_logs(caplog: pytest.LogCaptureFixture) -> None:
    """A language without a file yields English and an info log."""
    with caplog.at_level(logging.INFO, logger="clet.lib.strings"):
        assert load_strings("xx") == load_strings("en")
    assert any(r.levelno == logging.INFO for r in caplog.records)


def test_missing_key_falls_back_to_english(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A key absent from the language file keeps its English value."""
    (tmp_path / "en.json").write_text(json.dumps({"a": "A", "b": "B"}), encoding="utf-8")
    (tmp_path / "de.json").write_text(json.dumps({"a": "Ä"}), encoding="utf-8")
    monkeypatch.setattr(strings, "_STRINGS", tmp_path)
    assert load_strings("de") == {"a": "Ä", "b": "B"}


def test_unsupported_language_gets_english(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A language with no file (or an invalid primary subtag) gets English."""
    (tmp_path / "en.json").write_text(json.dumps({"a": "A"}), encoding="utf-8")
    monkeypatch.setattr(strings, "_STRINGS", tmp_path)
    assert load_strings("zz") == {"a": "A"}
    assert load_strings("../x") == {"a": "A"}


def test_template_keys_exist_in_english() -> None:
    """Every ``{{T:key}}`` used by a template is defined in en.json."""
    templates = resources.files("clet") / "data" / "templates"
    en = set(load_strings("en"))
    used = {
        key
        for f in templates.iterdir()
        if f.is_file()
        for key in re.findall(r"\{\{T:([^}]+)\}\}", f.read_text(encoding="utf-8"))
    }
    assert used
    assert used <= en


def test_french_has_no_extra_keys() -> None:
    """fr.json defines no key that en.json lacks."""
    folder = resources.files("clet") / "data" / "templates" / "strings"
    en = json.loads((folder / "en.json").read_text(encoding="utf-8"))
    fr = json.loads((folder / "fr.json").read_text(encoding="utf-8"))
    assert set(fr) <= set(en)
