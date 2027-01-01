# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""build-manifest command.

Adapted from ``se build-manifest`` of Standard Ebooks tools (https://github.com/standardebooks/tools).
"""

import logging
import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path

from clet.commands.clet_command import (
    CletCommand,
    exit_on_error,
    register_command,
)
from clet.i18n import translator
from clet.lib.batch import Output, replace_or_restore
from clet.lib.manifest_generator import rebuild_manifest
from clet.lib.opf_project import process_projects

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
_ = translator(__name__)


@register_command("build-manifest")
class BuildManifest(CletCommand):
    """build-manifest command."""

    _parser: ArgumentParser  # set by build_parser; validate_arguments reports usage errors through it

    def build_parser(self, parser: ArgumentParser) -> None:
        """Add the command's arguments to ``parser``."""
        self._parser = parser
        parser.add_argument("directories", nargs="+", type=Path, metavar="DIRECTORY", help=_("directories.help"))
        parser.add_argument("-s", "--stdout", action="store_true", help=_("stdout.help"))

    def validate_arguments(self, args: Namespace) -> Namespace:
        """Check that ``-s/--stdout`` is given with a single directory.

        Args:
            args: Parsed command-line arguments.

        Returns:
            ``args`` unchanged.

        Raises:
            SystemExit: Usage error (exit 2) through ``parser.error`` if the check fails.
        """
        if args.stdout and len(args.directories) > 1:
            self._parser.error(_("error.stdout-one-directory"))
        return args

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        self.validate_arguments(args)
        with exit_on_error(_logger):
            builds = process_projects(args.directories, rebuild_manifest, debug=_("debug.directory"))
            if args.stdout:
                sys.stdout.write(builds[0].shown)
                return
            outputs: list[Output] = [built.output for built in builds if built.output is not None]
            written = replace_or_restore(outputs)
            for path in written:
                _logger.info(_("info.manifest-written").format(path=path))
            if not written:
                _logger.info(_("info.no-change"))
