# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""semanticate command.

Adapted from ``se semanticate`` of Standard Ebooks tools (https://github.com/standardebooks/tools).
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
from clet.lib.files import read_text
from clet.lib.markup import normalize_tree, parse_markup
from clet.lib.markup_writer import format_tree
from clet.lib.semanticator import is_ignored, semanticate_tree

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
_ = translator(__name__)

_SUFFIXES = frozenset({".xhtml"})


@register_command("semanticate")
class Semanticate(CletCommand):
    """semanticate command."""

    def build_parser(self, parser: ArgumentParser) -> None:
        """Add the command's arguments to ``parser``."""
        parser.add_argument("targets", nargs="+", type=Path, metavar="TARGET", help=_("targets.help"))

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        outputs: list[tuple[Path, bytes]] = []
        with exit_on_error(_logger):
            files = discover_or_report(
                args.targets,
                _SUFFIXES,
                missing=_("error.target-missing"),
                no_files=_("warning.no-files"),
            )
            if files is None:
                return

            for path in files:
                _logger.debug(_("debug.file").format(path=path))
                text, _data = read_text(path)
                tree = parse_markup(path, text)
                normalize_tree(tree, path)
                root = tree.getroot()
                if is_ignored(root):
                    _logger.debug(_("debug.skip-ignored").format(path=path))
                    continue
                if semanticate_tree(root, path=path):
                    outputs.append((path, format_tree(tree, path=path).encode("utf-8")))

        with exit_on_error(_logger):
            written = replace_all(outputs)
            for path in written:
                _logger.info(_("info.file-semanticated").format(path=path))
            if not written:
                _logger.info(_("info.no-change"))
