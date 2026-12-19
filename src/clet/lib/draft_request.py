# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Offline validation of the ``create-draft`` options."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from clet.errors import CletError, ReportedError
from clet.i18n import I18n
from clet.lib.importers.importer_registry import QualifiedSource, classify_source, source_capabilities
from clet.lib.language import is_valid_language_tag
from clet.lib.licenses import License, select_license
from clet.lib.slug import slugify

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

_logger = logging.getLogger(__name__)
t = I18n(__name__, None)
_ = t.gettranslation


@dataclass(frozen=True)
class DraftRequest:
    """A validated ``create-draft`` request.

    Attributes:
        authors: Author names in command-line order; may be empty if the source can supply one.
        title: Title of the work; None if the source can supply it.
        language: Language tag, exactly as given.
        translator: Translator name, if any.
        illustrator: Illustrator name, if any.
        email: Contact email, if any.
        source: Kind and normalized URL of the import source, if any.
        license_: The selected license.
        output_dir: Directory in which the project directory is created.
        force: Replace an existing project directory.
    """

    authors: tuple[str, ...]
    title: str | None
    language: str
    translator: str | None
    illustrator: str | None
    email: str | None
    source: QualifiedSource | None
    license_: License
    output_dir: Path
    force: bool

    @classmethod
    def from_options(
        cls,
        *,
        author: Sequence[str] | None,
        title: str | None,
        language: str | None,
        translator: str | None,
        illustrator: str | None,
        email: str | None,
        source_url: str | None,
        license_: str | None,
        output_dir: Path,
        force: bool,
    ) -> DraftRequest:
        """Validate the options offline.

        Every problem is logged, then a single error is raised, so one run names
        them all. Author and title may be omitted if the source can supply
        them; they are re-checked after the import.

        Args:
            author: ``--author`` values.
            title: ``--title`` value.
            language: ``--language`` value.
            translator: ``--translator`` value.
            illustrator: ``--illustrator`` value.
            email: ``--email`` value.
            source_url: ``--source-url`` value.
            license_: ``--license`` value.
            output_dir: ``--output-dir`` value.
            force: ``--force`` flag.

        Returns:
            The validated request.

        Raises:
            ReportedError: If any problem was found (all already logged).
        """
        problems: list[str] = []

        source: QualifiedSource | None = None
        if source_url is not None:
            try:
                source = classify_source(source_url)
            except CletError as e:
                problems.append(str(e))
        capabilities = source_capabilities(source) if source else None

        authors = tuple(author or ())
        if not authors and not (capabilities and capabilities.author):
            problems.append(_("error.missing-option").format(option="--author"))
        for a in authors:
            _check_text("--author", a, problems, sluggable=True)

        if title is None:
            if not (capabilities and capabilities.title):
                problems.append(_("error.missing-option").format(option="--title"))
        else:
            _check_text("--title", title, problems, sluggable=True)

        if language is None or not language.strip():
            problems.append(_("error.missing-option").format(option="--language"))
        elif not is_valid_language_tag(language):
            problems.append(_("error.invalid-language").format(value=language))

        for option, value in (("--translator", translator), ("--illustrator", illustrator), ("--email", email)):
            if value is not None:
                _check_text(option, value, problems, sluggable=False)

        selected: License | None = None
        try:
            selected = select_license(license_, capabilities.license_rules if capabilities else None)
        except CletError as e:
            problems.append(str(e))

        if problems or selected is None or language is None:
            for problem in problems:
                _logger.error(problem)
            raise ReportedError(_("error.invalid-options").format(count=len(problems)))
        return cls(authors, title, language, translator, illustrator, email, source, selected, output_dir, force)


def _check_text(option: str, value: str, problems: list[str], *, sluggable: bool) -> None:
    """Append a problem if ``value`` is blank or, when ``sluggable``, has no slug."""
    if not value.strip():
        problems.append(_("error.blank-option").format(option=option))
        return
    if sluggable:
        try:
            slugify(value)
        except ValueError:
            problems.append(_("error.unsluggable").format(option=option, value=value))
