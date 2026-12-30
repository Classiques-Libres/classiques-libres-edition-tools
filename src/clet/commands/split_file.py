# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""split-file command."""

import logging
from argparse import ArgumentParser, ArgumentTypeError, Namespace
from itertools import count
from pathlib import Path
from typing import TYPE_CHECKING

from clet.commands.clet_command import (
    CletCommand,
    exit_on_error,
    register_command,
)
from clet.errors import SplitFileError
from clet.i18n import translator
from clet.lib.chapter_splitter import (
    SPLIT_MARKER,
    balance_tags,
    detect_language,
    plan_chapters,
    render_chapter,
    split_at_ids,
    split_into_chapters,
)
from clet.lib.chapter_writer import write_chapters
from clet.lib.files import read_text
from clet.lib.language import is_valid_language_tag
from clet.lib.templates import TEMPLATES_DIR

if TYPE_CHECKING:
    from collections.abc import Iterable

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
_ = translator(__name__)


@register_command("split-file")
class SplitFile(CletCommand):
    """split-file command."""

    _parser: ArgumentParser  # set by build_parser; validate_arguments reports usage errors through it

    def build_parser(self, parser: ArgumentParser) -> None:
        """Add the command's arguments to ``parser``."""
        self._parser = parser
        parser.add_argument("filename", type=Path, help=_("filename.help"))
        parser.add_argument("--ids", nargs="+", metavar="ID", help=_("ids.help"))
        parser.add_argument("--filenames", nargs="+", type=_filename, metavar="NAME", help=_("filenames.help"))
        parser.add_argument(
            "-f", "--filename-format", type=_filename_format, default="chapter-%n.xhtml", help=_("filename-format.help")
        )
        parser.add_argument("-s", "--start-at", type=_start_at, default=1, help=_("start-at.help"))
        parser.add_argument("-t", "--template-file", type=Path, help=_("template-file.help"))
        parser.add_argument("-l", "--language", help=_("language.help"))
        parser.add_argument("-o", "--output-dir", type=Path, default=Path(), help=_("output-dir.help"))
        parser.add_argument("--force", action="store_true", help=_("force.help"))

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        self.validate_arguments(args)
        start_at: int = args.start_at
        with exit_on_error(_logger):
            if args.template_file is not None:
                template = self._read(args.template_file)
            else:
                template = (TEMPLATES_DIR / "chapter.xhtml").read_text(encoding="utf-8")
            source: Path = args.filename
            text = self._read(source)
            if not text.strip():
                raise SplitFileError(_("error.no-content").format(path=source))
            language = self._resolve_language(args.language, text)
            if args.ids:
                segments = split_at_ids(text, args.ids)
                filenames: Iterable[str] = args.filenames
            else:
                segments = split_into_chapters(text)
                if SPLIT_MARKER not in text:
                    _logger.warning(_("warning.no-marker").format(path=source))
                fmt: str = args.filename_format
                filenames = (fmt.replace("%n", str(n)) for n in count(start_at))
            chapters = plan_chapters([balance_tags(s) for s in segments], start_at, filenames)
            rendered = [(c.filename, render_chapter(template, c, language)) for c in chapters]
            written = write_chapters(args.output_dir, rendered, source=source, force=args.force)
            for path in written:
                _logger.info(_("info.written").format(path=path))

    @staticmethod
    def _read(path: Path) -> str:
        """Read a UTF-8 file without its leading BOM, with the split-file error messages.

        Raises:
            SplitFileError: If the file is missing, not a regular file, unreadable or not valid UTF-8.
        """
        return read_text(path, error=SplitFileError, ns=__name__)[0]

    @staticmethod
    def _resolve_language(option: str | None, text: str) -> str:
        """Return ``--language`` if given (validated), else the language detected in the source.

        Raises:
            SplitFileError: If the option is invalid, or no option is given and none is detected.
        """
        if option is not None:
            if not is_valid_language_tag(option):
                raise SplitFileError(_("error.language-invalid").format(value=option))
            return option
        detected = detect_language(text)
        if detected is None:
            raise SplitFileError(_("error.language-required"))
        return detected

    def validate_arguments(self, args: Namespace) -> Namespace:
        """Check the options argparse cannot check one by one: ``--ids`` and ``--filenames`` together, same length.

        Args:
            args: Parsed command-line arguments.

        Returns:
            ``args`` unchanged.

        Raises:
            SystemExit: Usage error (exit 2) through ``parser.error`` if the check fails.
        """
        if (args.ids is None) != (args.filenames is None):
            self._parser.error(_("error.ids-filenames-together"))
        if args.ids is not None and len(args.ids) != len(args.filenames):
            self._parser.error(_("error.ids-filenames-length").format(ids=len(args.ids), filenames=len(args.filenames)))
        # TODO: validate output directory, check for existing files, etc.
        # TODO: validate file exists.
        return args


def _has_separator(value: str) -> bool:
    """Return whether ``value`` contains a path separator."""
    return "/" in value or "\\" in value


def _start_at(value: str) -> int:
    """Argparse type for ``--start-at``: a positive ASCII integer."""
    if not value.isascii() or not value.isdigit() or int(value) < 1:
        raise ArgumentTypeError(_("error.invalid-start-at").format(value=value))
    return int(value)


def _filename_format(value: str) -> str:
    """Argparse type for ``--filename-format``: contains ``%n`` and no path separator."""
    if "%n" not in value:
        raise ArgumentTypeError(_("error.format-missing-n").format(value=value))
    if _has_separator(value):
        raise ArgumentTypeError(_("error.format-separator").format(value=value))
    return value


def _filename(value: str) -> str:
    """Argparse type for each ``--filenames`` value: no path separator."""
    if _has_separator(value):
        raise ArgumentTypeError(_("error.filenames-separator").format(value=value))
    return value
