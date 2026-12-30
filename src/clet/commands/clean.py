# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""clean command.

Adapted from ``se clean`` of Standard Ebooks tools (https://github.com/standardebooks/tools).
"""

import logging
from argparse import ArgumentParser, Namespace
from pathlib import Path

from clet.commands.clet_command import (
    CletCommand,
    exit_on_error,
    register_command,
)
from clet.i18n import translator
from clet.lib.batch import discover_or_report, replace_all
from clet.lib.cleaner import format_text
from clet.lib.files import SUPPORTED_SUFFIXES, read_text

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
_ = translator(__name__)


@register_command("clean")
class Clean(CletCommand):
    """clean command."""

    def build_parser(self, parser: ArgumentParser) -> None:
        """Add the command's arguments to ``parser``."""
        parser.add_argument("targets", nargs="+", type=Path, help=_("targets.help"))

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        with exit_on_error(_logger):
            files = discover_or_report(
                args.targets,
                SUPPORTED_SUFFIXES,
                missing=_("error.target-missing"),
                no_files=_("warning.no-files"),
            )
            if files is None:
                return

            contents: list[tuple[Path, str, bytes]] = []
            for path in files:
                _logger.debug(_("debug.file").format(path=path))
                text, data = read_text(path)
                contents.append((path, text, data))

            outputs = [(path, format_text(path, text).encode("utf-8"), data) for path, text, data in contents]

            for path in replace_all([(path, encoded) for path, encoded, data in outputs if encoded != data]):
                _logger.info(_("info.file-cleaned").format(path=path))
