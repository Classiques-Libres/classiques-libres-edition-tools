# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Logging configuration for Classique Libres Toolbox."""

import logging
import sys
from pathlib import Path


def configure_console_logging() -> None:
    """Configure Basic Logging to the Standard Output."""
    logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(levelname)s - %(message)s")


def configure_file_logging(path: Path) -> None:
    """Configure a File Handler for the root logger.

    Args:
        path: File to append the timestamped logs to.

    Raises:
        OSError: If the file cannot be opened.
    """
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s - %(message)s"))
    logging.getLogger().addHandler(handler)
