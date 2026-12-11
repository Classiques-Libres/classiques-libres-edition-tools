# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Exception types raised by the Classiques Libres Edition Tools."""


class CletError(Exception):
    """Raised on any unrecoverable failure; message is user-facing."""


class ReportedError(CletError):
    """Raised after the messages were logged; the command exits 1 silently."""
