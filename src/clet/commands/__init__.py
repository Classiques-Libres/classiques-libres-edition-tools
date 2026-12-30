# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Classiques Libres CLI Commands.

Importing the package imports every module in it, which registers all commands in the registry.
"""

from clet.plugins import import_submodules

import_submodules(__name__, lambda _name: True)
