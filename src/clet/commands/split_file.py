# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""split-file command."""

import logging
from argparse import ArgumentParser, Namespace
from pathlib import Path

from clet.commands.clet_command import (
    CletCommand,
    exit_on_error,
    fail,
    register_command,
)
from clet.i18n import I18n

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
t = I18n(__name__, None)
_ = t.gettranslation


@register_command("split-file")
class SplitFile(CletCommand):
    """split-file command."""

    def build_parser(self, parser: ArgumentParser) -> ArgumentParser:
        """Builds the ArgumentParser for the Command."""
        parser.add_argument("-h", "--help", help=_("help.help", "clet.cli"), action="help")
        parser.add_argument("filename", help=_("filename.help"))
        parser.add_argument("-f", "--filename-format", default="chapter-%n.xhtml", help=_("filename-format.help"))
        parser.add_argument("-s", "--start-at", type=int, default=1, help=_("start-at.help"))
        parser.add_argument("-t", "--template-file", type=str, help=_("template-file.help"))
        parser.add_argument("-o", "--output-dir", type=Path, default=Path.cwd(), help=_("output-dir.help"))
        parser.add_argument("--force", action="store_true", help=_("force.help"))
        return parser

    def get_description(self, short: bool = True) -> str:
        """Returns a description of the Command."""
        return _("description.short") if short else _("description.long")

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        self.validate_arguments(args)
        with exit_on_error(_logger):
            _logger.debug(f"Splitting file with arguments: {args}")
            # TODO: call lib to split file using dependency injection
        _logger.info(_("info.split-file-completed"))

    def validate_arguments(self, args: Namespace) -> object:
        """Validate options and resolve missing source metadata."""
        if args.start_at < 0:
            fail(_("error.invalid-start-at").format(value=args.start_at), _logger)
        if "%n" not in args.filename_format:
            fail(_("error.format-missing-n").format(value=args.filename_format), _logger)
        # TODO: validate output directory, check for existing files, etc.
        # TODO: validate file exists.
        return args
