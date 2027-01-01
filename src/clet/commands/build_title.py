# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""build-title command.

Adapted from ``se build-title`` of Standard Ebooks tools (https://github.com/standardebooks/tools).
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
from clet.lib.batch import Output, discover_or_report, replace_or_restore
from clet.lib.opf_project import plan_output, read_tree
from clet.lib.title_generator import generate_title, set_title, title_elements

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
_ = translator(__name__)

_SUFFIXES = frozenset({".xhtml"})


@register_command("build-title")
class BuildTitle(CletCommand):
    """build-title command."""

    _parser: ArgumentParser  # set by build_parser; validate_arguments reports usage errors through it

    def build_parser(self, parser: ArgumentParser) -> None:
        """Add the command's arguments to ``parser``."""
        self._parser = parser
        parser.add_argument("targets", nargs="+", type=Path, metavar="TARGET", help=_("targets.help"))
        parser.add_argument("-s", "--stdout", action="store_true", help=_("stdout.help"))
        parser.add_argument("-n", "--no-newline", action="store_true", help=_("no-newline.help"))

    def validate_arguments(self, args: Namespace) -> Namespace:
        """Check that ``-n/--no-newline`` is given with ``-s/--stdout``.

        Args:
            args: Parsed command-line arguments.

        Returns:
            ``args`` unchanged.

        Raises:
            SystemExit: Usage error (exit 2) through ``parser.error`` if the check fails.
        """
        if args.no_newline and not args.stdout:
            self._parser.error(_("error.no-newline-needs-stdout"))
        return args

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        self.validate_arguments(args)
        outputs: list[Output] = []
        with exit_on_error(_logger):
            files = discover_or_report(
                args.targets,
                _SUFFIXES,
                missing=_("error.target-missing"),
                no_files=_("warning.no-files"),
            )
            if files is None:
                return
            if args.stdout and len(files) > 1:
                self._parser.error(_("error.stdout-one-file"))

            for path in files:
                _logger.debug(_("debug.file").format(path=path))
                tree, old = read_tree(path)
                root = tree.getroot()
                title = generate_title(root, path=path)
                if not title:
                    _logger.warning(_("warning.empty-title").format(path=path))
                if args.stdout:
                    sys.stdout.write(title if args.no_newline else title + "\n")
                    return
                if not title:
                    continue
                if not title_elements(root):
                    _logger.warning(_("warning.no-title-element").format(path=path))
                    continue
                set_title(root, title)
                if (output := plan_output(path, tree, old)) is not None:
                    outputs.append(output)

        with exit_on_error(_logger):
            written = replace_or_restore(outputs)
            for path in written:
                _logger.info(_("info.file-titled").format(path=path))
            if not written:
                _logger.info(_("info.no-change"))
