# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests that the ``build-*`` commands agree with the draft written by ``create-draft``."""

import logging
from pathlib import Path

import pytest
from helpers import locale_table, records, run_main, snapshot
from lxml import etree

from clet.commands import build_title, build_toc


def _canonical(path: Path) -> bytes:
    """Return the canonical form of an XML file, ignoring indentation and the XML declaration quoting."""
    parser = etree.XMLParser(remove_blank_text=True, resolve_entities=False, no_network=True)
    return etree.tostring(etree.parse(str(path), parser), method="c14n")


def test_draft_is_consistent_with_build_commands(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The manifest and spine already match the draft; title and ToC are stable after one run."""
    run_main(monkeypatch, ["create-draft", "--author", "Jean Dupont", "--title", "Titre", "--language", "fr",
                           "--output-dir", str(tmp_path)])  # fmt: skip
    (project,) = (p for p in tmp_path.iterdir() if not p.name.startswith("."))
    opf = project / "src" / "epub" / "content.opf"
    original = _canonical(opf)
    for command in ("build-manifest", "build-spine"):
        run_main(monkeypatch, [command, str(project)])
        # The draft is not in Formatted_Output form, so the first run re-serializes; the content stays equal.
        assert _canonical(opf) == original
        written = opf.read_bytes()
        run_main(monkeypatch, [command, str(project)])
        assert opf.read_bytes() == written

    caplog.set_level(logging.INFO)
    for command, module in (("build-title", build_title), ("build-toc", build_toc)):
        run_main(monkeypatch, [command, str(project)])
        first = snapshot(project)
        caplog.clear()
        run_main(monkeypatch, [command, str(project)])
        assert snapshot(project) == first
        assert locale_table()[module.__name__]["info.no-change"] in records(caplog, logging.INFO)
