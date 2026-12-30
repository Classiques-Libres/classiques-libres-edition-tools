# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the CletCommand base class."""

from argparse import Namespace

from clet.commands.clean import Clean


def test_validate_arguments_default_returns_args() -> None:
    """A command without an override gets its arguments back unchanged."""
    args = Namespace(targets=[])
    assert Clean().validate_arguments(args) is args
