# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Auto-import the modules of a package, so their registration decorators run."""

from __future__ import annotations

import importlib
import pkgutil
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


def import_submodules(package: str, predicate: Callable[[str], bool]) -> None:
    """Import the direct submodules of a package whose name matches a predicate.

    Sub-packages are skipped. The package is rescanned on every call; callers cache if needed.

    Args:
        package: Dotted name of the package, e.g. ``clet.commands``.
        predicate: Called with the short module name (``clean``); the module is imported if it returns True.
    """
    path = importlib.import_module(package).__path__
    for module in pkgutil.iter_modules(path, f"{package}."):
        if not module.ispkg and predicate(module.name.rpartition(".")[2]):
            importlib.import_module(module.name)
