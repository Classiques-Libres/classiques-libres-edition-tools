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
from clet.errors import CleanError, ReportedError
from clet.i18n import I18n
from clet.lib.cleaner import discover, format_text, read_text, replace_file

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
t = I18n(__name__, None)
_ = t.gettranslation


@register_command("clean")
class Clean(CletCommand):
    """clean command."""

    def build_parser(self, parser: ArgumentParser) -> ArgumentParser:
        """Builds the ArgumentParser for the Command."""
        parser.add_argument("-h", "--help", help=_("help.help", "clet.cli"), action="help")
        parser.add_argument("targets", nargs="+", type=Path, help=_("targets.help"))
        return parser

    def get_description(self, short: bool = True) -> str:
        """Returns a description of the Command."""
        return _("description.short") if short else _("description.long")

    def validate_arguments(self, args: Namespace) -> list[Path]:
        """Return the targets; argparse already requires at least one.

        Args:
            args: Parsed command-line arguments.

        Returns:
            The files and directories to clean.
        """
        return list(args.targets)

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        with exit_on_error(_logger):
            found = discover(self.validate_arguments(args))
            for path in found.missing:
                _logger.error(_("error.target-missing").format(path=path))
            if found.missing:
                raise ReportedError
            for path in found.skipped:
                _logger.warning(_("warning.unsupported").format(path=path))
            if not found.files:
                _logger.warning(_("warning.no-files"))
                return

            contents: list[tuple[Path, str, bytes]] = []
            for path in found.files:
                _logger.debug(_("debug.file").format(path=path))
                text, data = read_text(path)
                contents.append((path, text, data))

            outputs = [(path, format_text(path, text), data) for path, text, data in contents]

            rewritten: list[Path] = []
            for path, output, data in outputs:
                encoded = output.encode("utf-8")
                if encoded == data:
                    continue
                try:
                    replace_file(path, encoded)
                except CleanError as error:
                    _logger.error(str(error))
                    if rewritten:
                        _logger.warning(_("warning.rewritten").format(paths=", ".join(str(p) for p in rewritten)))
                    else:
                        _logger.warning(_("warning.none-rewritten"))
                    raise ReportedError from error
                rewritten.append(path)

            for path in rewritten:
                _logger.info(_("info.file-cleaned").format(path=path))
