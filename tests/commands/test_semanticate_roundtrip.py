# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Round-trip: semanticating a fresh ``create-draft`` project twice changes nothing the second time."""

import logging
from pathlib import Path

import pytest
from helpers import records, run_main


def contents(root: Path) -> dict[str, bytes]:
    """Return the bytes of every file under ``root``."""
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_create_draft_then_semanticate_twice_is_stable(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    """The second semanticate exits 0, logs info.no-change and leaves every file byte-identical."""
    run_main(monkeypatch, ["create-draft", "--author", "Jean Dupont", "--title", "Le Livre", "--language", "fr",
                           "--output-dir", str(tmp_path)])  # fmt: skip
    (project,) = (p for p in tmp_path.iterdir() if not p.name.startswith("."))

    run_main(monkeypatch, ["semanticate", str(project)])  # returns normally on exit 0
    after_first = contents(project)
    assert any(name.endswith(".xhtml") for name in after_first)

    caplog.clear()
    with caplog.at_level(logging.INFO):
        run_main(monkeypatch, ["semanticate", str(project)])

    assert contents(project) == after_first
    assert records(caplog, logging.INFO) == ["no file needed semantic changes."]
