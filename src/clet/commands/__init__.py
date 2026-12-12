# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Classiques Libres CLI Commands."""

from collections.abc import Iterator
from pathlib import Path

# Build list of all Modules (.py files) in this package.
# Importing the package will register all commands in the registry.
modules: Iterator[Path] = Path(__file__).parent.glob("*.py")
__all__ = [  # pyright: ignore[reportUnsupportedDunderAll]
    f.name[:-3] for f in modules if f.is_file() and not f.name.endswith("__init__.py")
]
