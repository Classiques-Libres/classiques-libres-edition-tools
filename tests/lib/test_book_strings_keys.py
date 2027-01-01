# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the keys of the shipped book strings (build-commands Req 15.1, 15.3)."""

from __future__ import annotations

import json
from importlib import resources

import pytest

TOKENS = (
    "halftitlepage",
    "dedication",
    "preamble",
    "introduction",
    "foreword",
    "preface",
    "epigraph",
    "prologue",
    "afterword",
    "appendix",
    "glossary",
    "endnotes",
    "loi",
    "imprint",
    "colophon",
    "copyright-page",
    "bibliography",
    "index",
)
KEYS = (
    "title-titlepage",
    "title-frontispiece",
    "toc-halftitlepage",
    "toc-epigraph",
    *(f"title-type-{token}" for token in TOKENS),
)
FRENCH = {
    "title-titlepage": "Page de titre",
    "title-type-halftitlepage": "Faux-titre",
    "title-type-epigraph": "Épigraphe",
    "title-type-preface": "Préface",
    "title-type-foreword": "Avant-propos",
    "title-type-introduction": "Introduction",
    "title-type-dedication": "Dédicace",
    "title-type-prologue": "Prologue",
    "title-type-afterword": "Postface",
    "title-type-appendix": "Annexe",
    "title-type-glossary": "Glossaire",
    "title-type-endnotes": "Notes",
    "title-type-colophon": "Colophon",
    "title-type-copyright-page": "Mentions légales",
}


def _table(language: str) -> dict[str, str]:
    """Reads a shipped strings table.

    Args:
        language: Primary language subtag.

    Returns:
        The key/value table.
    """
    path = resources.files("clet") / "data" / "templates" / "strings" / f"{language}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("language", ["en", "fr"])
def test_required_keys_are_non_empty(language: str) -> None:
    """Every key of Req 15.1 exists with a non-empty value."""
    table = _table(language)
    assert [key for key in KEYS if not table.get(key, "").strip()] == []


def test_french_values() -> None:
    """The French values are the standard publishing terms of Req 15.3."""
    table = _table("fr")
    assert {key: table.get(key) for key in FRENCH} == FRENCH
