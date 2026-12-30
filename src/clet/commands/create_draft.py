# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""create-draft command."""

import logging
from argparse import ArgumentParser, ArgumentTypeError, Namespace
from collections.abc import Callable
from pathlib import Path

from clet.commands.clet_command import (
    CletCommand,
    exit_on_error,
    register_command,
)
from clet.i18n import translator
from clet.lib.draft_builder import build_draft
from clet.lib.draft_request import DraftRequest
from clet.lib.licenses import LICENSES

MAX_AUTHORS = 10
MAX_AUTHOR_LEN = 200
MAX_TITLE_LEN = 300

# Configure logging
_logger = logging.getLogger(__name__)
# Configure i18n translations
_ = translator(__name__)


@register_command("create-draft")
class CreateDraft(CletCommand):
    """create-draft command."""

    _parser: ArgumentParser  # set by build_parser; validate_arguments reports usage errors through it

    def build_parser(self, parser: ArgumentParser) -> None:
        """Add the command's arguments to ``parser``."""
        self._parser = parser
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
        parser.add_argument("--language", type=str, help=_("language.help"))
        parser.add_argument("--source-url", help=_("source-url.help"))
        parser.add_argument("--output-dir", type=Path, default=Path(), help=_("output-dir.help"))
        parser.add_argument("--license", help=_("license.help").format(supported=", ".join(LICENSES)))
        parser.add_argument("--force", action="store_true", help=_("force.help"))

    def main(self, args: Namespace) -> None:
        """Entry point for the Command."""
        with exit_on_error(_logger):
            request = self.validate_arguments(args)
            path = build_draft(request)
        _logger.info(_("info.create-draft-completed").format(path=path))

    def validate_arguments(self, args: Namespace) -> DraftRequest:
        """Validate the options offline and return the request.

        Raises:
            SystemExit: Usage error (exit 2) through ``parser.error`` if more than ``MAX_AUTHORS`` authors are given.
            ReportedError: If ``DraftRequest.from_options`` rejects the options (all already logged).
        """
        if args.author and len(args.author) > MAX_AUTHORS:
            self._parser.error(_("error.author-count").format(count=len(args.author)))
        return DraftRequest.from_options(
            author=args.author,
            title=args.title,
            language=args.language,
            translator=args.translator,
            illustrator=args.illustrator,
            email=args.email,
            source_url=args.source_url,
            license_=args.license,
            output_dir=args.output_dir,
            force=args.force,
        )


def _bounded(max_len: int, key: str) -> Callable[[str], str]:
    """Return an argparse type that trims and rejects values over ``max_len``."""

    def convert(value: str) -> str:
        value = value.strip()
        if len(value) > max_len:
            raise ArgumentTypeError(_(key).format(value=value))
        return value

    return convert
