# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.plugins."""

import sys
from pathlib import Path

import pytest

from clet.plugins import import_submodules


def test_import_submodules_imports_matching_modules_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only non-package submodules accepted by the predicate (given the short name) are imported."""
    package = tmp_path / "clet_plugins_pkg"
    (package / "sub_pkg").mkdir(parents=True)
    for name in ("__init__.py", "a_plugin.py", "b_other.py", "sub_pkg/__init__.py"):
        (package / name).write_text("", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))  # pyright: ignore[reportUnknownMemberType]  (untyped in pytest)
    try:
        import_submodules("clet_plugins_pkg", lambda name: name != "b_other")
        loaded = {name for name in sys.modules if name.startswith("clet_plugins_pkg.")}
        assert loaded == {"clet_plugins_pkg.a_plugin"}
    finally:
        for name in [name for name in sys.modules if name.startswith("clet_plugins_pkg")]:
            del sys.modules[name]
