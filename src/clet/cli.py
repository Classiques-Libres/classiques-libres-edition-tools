# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""CLI entry point for the Classiques Libres Edition Tools."""

import logging
from argparse import ArgumentParser
from pathlib import Path

# Importing a module of clet.commands first runs the package __init__, which imports and registers every command.
import clet.commands.clet_command as registry
from clet.i18n import translator
from clet.logs import configure_console_logging, configure_file_logging
from clet.version import get_version_string

_logger = logging.getLogger(__name__)
# Configure i18n translations
_ = translator(__name__)


def build_parser() -> ArgumentParser:
    """Builds the ArgumentParser for the CLI tool."""
    parser = ArgumentParser(description=_("description"), epilog=_("epilog"), add_help=False)
    parser.add_argument("-h", "--help", help=_("help.help"), action="help")
    parser.add_argument(
        "-V",
        "--version",
        help=_("version.help"),
        action="version",
        version=_("version").format(version=get_version_string()),
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-v", "--verbose", help=_("verbose.help"), action="store_true")
    group.add_argument("-q", "--quiet", help=_("quiet.help"), action="store_true")
    parser.add_argument("--log-file", help=_("log-file.help"), type=Path, metavar="FILE")
    sub_parsers = parser.add_subparsers(help=_("commands"), dest="command")
    sorted_cmds = dict(sorted(registry.CMD_REGISTRY.items()))
    for name, cls in sorted_cmds.items():
        command = cls()
        cmd_parser = sub_parsers.add_parser(
            name,
            help=command.get_description(short=True),
            description=command.get_description(short=False),
            epilog=_("epilog"),
            add_help=False,
        )
        cmd_parser.add_argument("-h", "--help", help=_("help.help"), action="help")
        command.build_parser(cmd_parser)
        cmd_parser.set_defaults(run=command.main)
    return parser


def main() -> None:
    """Entry point for the Classiques Libres Tools CLI."""
    configure_console_logging()
    parser = build_parser()
    args = parser.parse_args()
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    if args.quiet:
        logging.getLogger().setLevel(logging.WARNING)
    if args.log_file is not None:
        try:
            configure_file_logging(args.log_file)
        except OSError as e:
            parser.error(_("log-file.error").format(error=e))
    if args.command:
        _logger.debug("Calling Command: %s", args.command)
        args.run(args)
    else:
        _logger.debug("No Command called")
        parser.print_help()


if __name__ == "__main__":
    main()
