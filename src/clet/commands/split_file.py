# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""split-file command."""

import logging
from argparse import ArgumentParser, Namespace
from importlib import resources
from pathlib import Path

from clet.commands.clet_command import (
    CletCommand,
    exit_on_error,
    register_command,
)
from clet.errors import CletError, SplitFileError
from clet.i18n import I18n
from clet.lib.chapter_splitter import (
    SPLIT_MARKER,
    detect_language,
    plan_chapters,
    plan_named_chapters,
    read_utf8,
    render_chapter,
    split_at_ids,
    split_into_chapters,
)
from clet.lib.chapter_writer import write_chapters
from clet.lib.language import is_valid_language_tag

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
        parser.add_argument("filename", type=Path, help=_("filename.help"))
        parser.add_argument("--ids", nargs="+", metavar="ID", help=_("ids.help"))
        parser.add_argument("--filenames", nargs="+", metavar="NAME", help=_("filenames.help"))
        parser.add_argument("-f", "--filename-format", default="chapter-%n.xhtml", help=_("filename-format.help"))
        parser.add_argument("-s", "--start-at", default="1", help=_("start-at.help"))
        parser.add_argument("-t", "--template-file", type=Path, help=_("template-file.help"))
        parser.add_argument("-l", "--language", help=_("language.help"))
        parser.add_argument("-o", "--output-dir", type=Path, default=Path.cwd(), help=_("output-dir.help"))
        parser.add_argument("--force", action="store_true", help=_("force.help"))
        return parser

    def get_description(self, short: bool = True) -> str:
        """Returns a description of the Command."""
        return _("description.short") if short else _("description.long")

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        with exit_on_error(_logger):
            start_at = self.validate_arguments(args)
            if args.template_file is not None:
                template = read_utf8(args.template_file)
            else:
                template = (resources.files("clet") / "data" / "templates" / "chapter.xhtml").read_text(
                    encoding="utf-8"
                )
            source: Path = args.filename
            text = read_utf8(source)
            if not text.strip():
                raise SplitFileError(_("error.no-content").format(path=source))
            language = self._resolve_language(args.language, text)
            if args.ids:
                chapters = plan_named_chapters(split_at_ids(text, args.ids), start_at, args.filenames)
            else:
                segments = split_into_chapters(text)
                if SPLIT_MARKER not in text:
                    _logger.warning(_("warning.no-marker").format(path=source))
                chapters = plan_chapters(segments, start_at, args.filename_format)
            rendered = [(c.filename, render_chapter(template, c, language)) for c in chapters]
            written = write_chapters(args.output_dir, rendered, source=source, force=args.force)
            for path in written:
                _logger.info(_("info.written").format(path=path))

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

    def validate_arguments(self, args: Namespace) -> int:
        """Validate options.

        Args:
            args: Parsed command-line arguments.

        Returns:
            The first chapter number (``--start-at``) as an int.

        Raises:
            CletError: If ``--start-at`` is not a positive ASCII integer, or ``--filename-format``
                lacks ``%n`` or contains a path separator.
        """
        start_at: str = args.start_at
        if not start_at.isascii() or not start_at.isdigit() or int(start_at) < 1:
            raise CletError(_("error.invalid-start-at").format(value=start_at))
        fmt: str = args.filename_format
        if "%n" not in fmt:
            raise CletError(_("error.format-missing-n").format(value=fmt))
        if "/" in fmt or "\\" in fmt:
            raise CletError(_("error.format-separator").format(value=fmt))
        if (args.ids is None) != (args.filenames is None):
            raise CletError(_("error.ids-filenames-together"))
        if args.ids is not None:
            if len(args.ids) != len(args.filenames):
                raise CletError(
                    _("error.ids-filenames-length").format(ids=len(args.ids), filenames=len(args.filenames))
                )
            for name in args.filenames:
                if "/" in name or "\\" in name:
                    raise CletError(_("error.filenames-separator").format(value=name))
        # TODO: validate output directory, check for existing files, etc.
        # TODO: validate file exists.
        return int(start_at)
