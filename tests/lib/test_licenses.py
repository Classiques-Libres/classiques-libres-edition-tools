# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.licenses."""

from __future__ import annotations

import json
import logging
from importlib import resources

import pytest

from clet.errors import CletError
from clet.lib.importers.importer_registry import classify_source, source_capabilities
from clet.lib.licenses import LICENSES, LicenseRules, select_license


def test_default_is_cc_by_sa_4_0() -> None:
    """No value and no source gives cc-by-sa-4.0."""
    assert select_license(None, None).id == "cc-by-sa-4.0"
    assert (
        select_license(None, source_capabilities(classify_source("https://gutenberg.org/ebooks/1")).license_rules).id
        == "cc-by-sa-4.0"
    )


def test_wikisource_default(caplog: pytest.LogCaptureFixture) -> None:
    """Wikisource defaults to cc-by-sa-4.0 with an info log."""
    with caplog.at_level(logging.INFO):
        rules = source_capabilities(classify_source("https://wikisource.org/wiki/Test")).license_rules
        assert select_license(None, rules).id == "cc-by-sa-4.0"
    assert any(r.levelno == logging.INFO and "Wikisource" in r.getMessage() for r in caplog.records)


def test_wikisource_cc0_warns(caplog: pytest.LogCaptureFixture) -> None:
    """Explicit cc0 with Wikisource warns but is honored."""
    with caplog.at_level(logging.INFO):
        rules = source_capabilities(classify_source("https://wikisource.org/wiki/Test")).license_rules
        assert select_license("CC0-1.0", rules).id == "cc0-1.0"
    assert any(r.levelno == logging.WARNING and "Wikisource" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("key", list(LICENSES))
def test_case_insensitive(key: str) -> None:
    """Lookup ignores case."""
    assert select_license(key.upper(), None) is LICENSES[key]


def test_unknown_lists_supported() -> None:
    """An unknown id raises CletError naming the supported ids."""
    with pytest.raises(CletError) as e:
        select_license("mit", None)
    assert all(key in str(e.value) for key in LICENSES)


def test_unknown_source_default_is_reported() -> None:
    """An importer cannot silently select an unsupported default."""
    with pytest.raises(CletError, match="unknown license"):
        select_license(None, LicenseRules("not-a-license"))


@pytest.mark.parametrize("key", list(LICENSES))
@pytest.mark.parametrize("part", ["name", "heading", "notice-before", "notice-after"])
def test_en_strings_cover_every_license(key: str, part: str) -> None:
    """Every supported license has name/heading/notice entries in the English book strings."""
    strings = json.loads(
        (resources.files("clet") / "data" / "templates" / "strings" / "en.json").read_text(encoding="utf-8")
    )
    assert strings.get(f"license-{key}-{part}")
