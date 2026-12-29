# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""typogrify command.

Adapted from ``se typogrify`` of Standard Ebooks tools (https://github.com/standardebooks/tools).
"""

import logging
from argparse import ArgumentParser, Namespace
from pathlib import Path

from clet.commands.clet_command import (
    CletCommand,
    exit_on_error,
    register_command,
)
from clet.errors import CletError, ReportedError
from clet.i18n import I18n
from clet.lib.cleaner import discover, format_tree, normalize_tree, parse_markup, read_text, replace_file
from clet.lib.typographer import typogrify_tree

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
t = I18n(__name__, None)
_ = t.gettranslation

_SUFFIXES = frozenset({".xhtml"})


@register_command("typogrify")
class Typogrify(CletCommand):
    """typogrify command."""

    def build_parser(self, parser: ArgumentParser) -> ArgumentParser:
        """Builds the ArgumentParser for the Command."""
        parser.add_argument("-h", "--help", help=_("help.help", "clet.cli"), action="help")
        parser.add_argument("targets", nargs="+", type=Path, metavar="TARGET", help=_("targets.help"))
        parser.add_argument("-n", "--no-quotes", action="store_true", help=_("no-quotes.help"))
        return parser

    def get_description(self, short: bool = True) -> str:
        """Returns a description of the Command."""
        return _("description.short") if short else _("description.long")

    def validate_arguments(self, args: Namespace) -> list[Path]:
        """Return the targets; argparse already requires at least one.

        Args:
            args: Parsed command-line arguments.

        Returns:
            The files and directories to typogrify.
        """
        return list(args.targets)

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        outputs: list[tuple[Path, bytes]] = []
        with exit_on_error(_logger):
            found = discover(self.validate_arguments(args), _SUFFIXES)
            for path in found.missing:
                _logger.error(_("error.target-missing").format(path=path))
            if found.missing:
                raise ReportedError
            for path in found.skipped:
                _logger.warning(_("warning.unsupported").format(path=path))
            if not found.files:
                _logger.warning(_("warning.no-files"))
                return

            for path in found.files:
                _logger.debug(_("debug.file").format(path=path))
                text, _data = read_text(path)
                tree = parse_markup(path, text)
                normalize_tree(tree, path)
                if typogrify_tree(tree.getroot(), path=path, quotes=not args.no_quotes):
                    outputs.append((path, format_tree(tree, path=path).encode("utf-8")))

        with exit_on_error(_logger):
            written: list[Path] = []
            for path, data in outputs:
                try:
                    replace_file(path, data)
                except CletError as error:
                    _logger.error(str(error))
                    if written:
                        _logger.warning(_("warning.rewritten").format(paths=", ".join(str(p) for p in written)))
                    else:
                        _logger.warning(_("warning.none-rewritten"))
                    raise ReportedError from error
                written.append(path)
            for path in written:
                _logger.info(_("info.file-typogrified").format(path=path))
            if not written:
                _logger.info(_("info.no-change"))
