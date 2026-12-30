# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the semantics registry."""

from __future__ import annotations

import pytest

from clet.lib.semantics import semantics_registry as registry


@pytest.fixture(autouse=True)
def _registry(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    """Use a copy of the registry, with fr and en present even if their Rule_Sets are missing."""
    registry._load_semantics()  # pyright: ignore[reportPrivateUsage]
    patched = dict(registry._REGISTRY)  # pyright: ignore[reportPrivateUsage]
    patched.setdefault("fr", ())
    patched.setdefault("en", ())
    monkeypatch.setattr(registry, "_REGISTRY", patched)


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("fr", "fr"),
        ("FR", "fr"),
        ("fr-FR", "fr"),
        ("en", "en"),
        ("EN-us", "en"),
        ("en-GB", "en"),
        ("de", None),
        ("la", None),
        ("", None),
        (" ", None),
        (None, None),
    ],
)
def test_rule_key(tag: str | None, expected: str | None) -> None:
    """The primary subtag selects the Rule_Set; unknown or blank tags give None."""
    assert registry.rule_key(tag) == expected


def test_duplicate_registration_raises() -> None:
    """Registering a language twice is an error."""
    registry.register_semantics("xx", ())
    with pytest.raises(ValueError, match="Duplicate semantics: xx"):
        registry.register_semantics("xx", ())
