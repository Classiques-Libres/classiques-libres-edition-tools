# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""interactive-replace command.

Adapted from ``se interactive-replace`` of Standard Ebooks tools (https://github.com/standardebooks/tools).
"""

import logging
import re
import sys
from argparse import ArgumentParser, Namespace
from collections.abc import Iterable
from pathlib import Path
from typing import TextIO

from clet.commands.clet_command import (
    CletCommand,
    exit_on_error,
    register_command,
)
from clet.errors import InteractiveReplaceError
from clet.i18n import translator
from clet.lib.batch import discover_or_report
from clet.lib.interactive_replacer import (
    apply_decisions,
    compile_pattern,
    decide,
    markers_for,
    read_answer,
    read_file,
    render_match,
    write_file,
    write_out,
)

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
_ = translator(__name__)

_SUFFIXES = frozenset({".xhtml"})
_SIGINT_STATUS = 130


@register_command("interactive-replace")
class InteractiveReplace(CletCommand):
    """interactive-replace command."""

    def __init__(self, stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
        """Store optional streams; ``sys.stdin`` and ``sys.stdout`` are resolved when the command runs."""
        self._stdin = stdin
        self._stdout = stdout

    def build_parser(self, parser: ArgumentParser) -> None:
        """Add the command's arguments to ``parser``."""
        parser.add_argument("regex", help=_("regex.help"))
        parser.add_argument("replace", help=_("replace.help"))
        parser.add_argument("targets", nargs="+", type=Path, metavar="TARGET", help=_("targets.help"))
        parser.add_argument("-d", "--dot-all", action="store_true", help=_("dot-all.help"))
        parser.add_argument("-i", "--ignore-case", action="store_true", help=_("ignore-case.help"))
        parser.add_argument("-m", "--multiline", action="store_true", help=_("multiline.help"))

        # ponytail: argparse has no switch for intermixed subparsers; swap the method around the call.
        original = parser.parse_known_args

        def intermixed(args: Iterable[str] | None = None, namespace: None = None) -> tuple[Namespace, list[str]]:
            parser.parse_known_args = original  # pyright: ignore[reportAttributeAccessIssue]
            try:
                return parser.parse_known_intermixed_args(None if args is None else list(args), namespace)
            finally:
                parser.parse_known_args = intermixed  # pyright: ignore[reportAttributeAccessIssue]

        parser.parse_known_args = intermixed  # pyright: ignore[reportAttributeAccessIssue]

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        stdin = self._stdin or sys.stdin
        stdout = self._stdout or sys.stdout
        flags = re.NOFLAG
        if args.dot_all:
            flags |= re.DOTALL
        if args.ignore_case:
            flags |= re.IGNORECASE
        if args.multiline:
            flags |= re.MULTILINE

        with exit_on_error(_logger):
            pattern = compile_pattern(args.regex, args.replace, flags)
            files = discover_or_report(
                args.targets,
                _SUFFIXES,
                missing=_("error.target-missing"),
                no_files=_("warning.no-files"),
            )
        if files is None:
            return

        markers = markers_for(stdout)
        any_match = read_error = write_error = False
        stop: str | None = None
        files_written = accepted_written = 0

        for path in files:
            _logger.debug(_("debug.file").format(path=path))
            try:
                text, bom = read_file(path)
            except InteractiveReplaceError as error:
                _logger.error(str(error))
                read_error = True
                continue
            matches = list(pattern.finditer(text))
            if not matches:
                continue
            expansions = [m.expand(args.replace) for m in matches]
            any_match = True
            write_out(stdout, _("header").format(path=path, count=len(matches)) + "\n")

            def ask(
                k: int, text: str = text, matches: list[re.Match[str]] = matches, expansions: list[str] = expansions
            ) -> str:
                write_out(
                    stdout,
                    render_match(text, matches[k], expansions[k], index=k + 1, total=len(matches), markers=markers),
                )
                return read_answer(stdin, stdout)

            accepted, stop = decide(len(matches), ask)
            new = apply_decisions(text, matches, expansions, accepted)
            if new != text:
                try:
                    write_file(path, new, bom=bom)
                except InteractiveReplaceError as error:
                    _logger.error(str(error))
                    write_error = True
                    break
                count = sum(accepted)
                files_written += 1
                accepted_written += count
                _logger.info(_("info.file-written").format(path=path, count=count))
            if stop:
                break

        if not any_match:
            _logger.warning(_("warning.no-match"))
        _logger.info(_("info.summary").format(files=files_written, count=accepted_written))
        if stop == "interrupt":
            _logger.warning(_("warning.interrupted"))
        if write_error:
            sys.exit(1)
        if stop == "interrupt":
            sys.exit(_SIGINT_STATUS)
        if read_error:
            sys.exit(1)
