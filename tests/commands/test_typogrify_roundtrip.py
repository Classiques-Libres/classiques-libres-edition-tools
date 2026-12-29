# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Round-trip: a fresh ``create-draft`` project is already typographically clean."""

import sys
from pathlib import Path

import pytest

from clet import cli


def run(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``cli.main()`` with the given command-line arguments."""
    monkeypatch.setattr(sys, "argv", ["clet", *args])
    cli.main()


def state(root: Path) -> dict[str, tuple[bytes, int]]:
    """Return the bytes and mtime of every file under ``root``."""
    return {str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_create_draft_then_typogrify_rewrites_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lang: str
) -> None:
    """Typogrify exits 0 on a new draft and leaves every file untouched."""
    run(monkeypatch, "create-draft", "--author", "Jean Dupont", "--title", "Le Livre", "--language", lang,
        "--output-dir", str(tmp_path))  # fmt: skip
    (project,) = (p for p in tmp_path.iterdir() if not p.name.startswith("."))
    before = state(project)
    assert any(name.endswith(".xhtml") for name in before)

    run(monkeypatch, "typogrify", str(project))  # returns normally on exit 0

    assert state(project) == before
