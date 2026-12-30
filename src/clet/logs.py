# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Logging configuration for Classiques Libres Toolbox."""

import logging
import sys
from pathlib import Path


def configure_console_logging() -> None:
    """Log INFO and above from the root logger to the current standard output.

    Unlike ``logging.basicConfig``, the handler is added even when the root logger already has handlers
    (e.g. pytest's capture handlers), and those handlers are kept.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(levelname)s - %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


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
