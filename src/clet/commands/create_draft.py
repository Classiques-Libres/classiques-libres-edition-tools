# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""create-draft command."""

import logging
from argparse import ArgumentParser, ArgumentTypeError, Namespace
from pathlib import Path

from clet.commands.clet_command import (
    CletCommand,
    exit_on_error,
    register_command,
)
from clet.errors import CletError
from clet.i18n import I18n
from clet.lib.draft_builder import build_draft
from clet.lib.draft_request import DraftRequest
from clet.lib.licenses import LICENSES

MAX_AUTHORS = 10
MAX_AUTHOR_LEN = 200
MAX_TITLE_LEN = 300
MAX_LANGUAGE_LEN = 35

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
t = I18n(__name__, None)
_ = t.gettranslation


@register_command("create-draft")
class CreateDraft(CletCommand):
    """create-draft command."""

    def build_parser(self, parser: ArgumentParser) -> ArgumentParser:
        """Builds the ArgumentParser for the Command."""
        parser.add_argument("-h", "--help", help=_("help.help", "clet.cli"), action="help")
        parser.add_argument(
            "--author", action="append", type=_bounded(MAX_AUTHOR_LEN, "error.author-length"), help=_("author.help")
        )
        parser.add_argument("--title", type=_bounded(MAX_TITLE_LEN, "error.title-length"), help=_("title.help"))
        parser.add_argument(
            "--translator", type=_bounded(MAX_AUTHOR_LEN, "error.translator-length"), help=_("translator.help")
        )
        parser.add_argument(
            "--illustrator", type=_bounded(MAX_AUTHOR_LEN, "error.illustrator-length"), help=_("illustrator.help")
        )
        parser.add_argument("--email", help=_("email.help"))
        parser.add_argument(
            "--language", type=_bounded(MAX_LANGUAGE_LEN, "error.language-length"), help=_("language.help")
        )
        parser.add_argument("--source-url", help=_("source-url.help"))
        parser.add_argument("--output-dir", type=Path, default=Path.cwd(), help=_("output-dir.help"))
        parser.add_argument("--license", help=_("license.help").format(supported=", ".join(LICENSES)))
        parser.add_argument("--force", action="store_true", help=_("force.help"))
        return parser

    def get_description(self, short: bool = True) -> str:
        """Returns a description of the Command."""
        return _("description.short") if short else _("description.long")

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        with exit_on_error(_logger):
            request = self.validate_arguments(args)
            path = build_draft(request)
        _logger.info(_("info.create-draft-completed").format(path=path))

    def validate_arguments(self, args: Namespace) -> DraftRequest:
        """Validate the options offline and return the request."""
        if args.author and len(args.author) > MAX_AUTHORS:
            raise CletError(_("error.author-count").format(count=len(args.author)))
        return DraftRequest.from_options(
            author=args.author,
            title=args.title,
            language=args.language,
            translator=args.translator,
            illustrator=args.illustrator,
            email=args.email,
            source_url=args.source_url,
            license=args.license,
            output_dir=args.output_dir,
            force=args.force,
        )


def _bounded(max_len: int, key: str):
    """Return an argparse type that trims and rejects values over ``max_len``."""

    def convert(value: str) -> str:
        value = value.strip()
        if len(value) > max_len:
            raise ArgumentTypeError(_(key).format(value=value))
        return value

    return convert
