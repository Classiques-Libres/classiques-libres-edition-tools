# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Supported book licenses and license selection.

Notes:
-----
This module refers to `Creative Commons licenses`_ (ex: CC BY-SA 4.0) and
`Public Domain licenses`_ (CC0).

.. _`Creative Commons licenses`:
   https://creativecommons.org/licenses/
.. _`Public Domain licenses`:
   https://creativecommons.org/publicdomain/
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from clet.errors import CletError
from clet.i18n import I18n
from clet.lib.importers.importer_registry import SourceKind

_logger = logging.getLogger(__name__)
t = I18n(__name__, None)
_ = t.gettranslation

DEFAULT_LICENSE_ID = "cc-by-sa-4.0"
WIKISOURCE_LICENSE_ID = "cc-by-sa-4.0"


@dataclass(frozen=True)
class License:
    """A license a book can be published under.

    Attributes:
        id: Lowercase license identifier, e.g. ``cc0-1.0``.
        url: Canonical license URL.
        attribution: True if the source must be credited on the uncopyright page.
    """

    id: str
    url: str
    attribution: bool


LICENSES: dict[str, License] = {
    lic.id: lic
    for lic in (
        License("cc0-1.0", "https://creativecommons.org/publicdomain/zero/1.0/", False),
        License("cc-by-4.0", "https://creativecommons.org/licenses/by/4.0/", True),
        License("cc-by-sa-4.0", "https://creativecommons.org/licenses/by-sa/4.0/", True),
    )
}


def select_license(value: str | None, source_kind: str | None) -> License:
    """Pick the license for a draft.

    Without ``value``, the default is ``cc-by-sa-4.0``. For public domain, one
    must explicitly specify ``cc0-1.0``. Explicit ``cc0-1.0`` with a Wikisource
    source logs a warning.

    Args:
        value: The ``--license`` value, matched case-insensitively, or None.
        source_kind: The kind of the import source, or None.

    Returns:
        The selected license.

    Raises:
        CletError: If ``value`` is not a supported license id.
    """
    wikisource = source_kind == SourceKind.WIKISOURCE
    if value is None:
        if wikisource:
            _logger.info(_("info.wikisource-default").format(license=WIKISOURCE_LICENSE_ID))
            return LICENSES[WIKISOURCE_LICENSE_ID]
        return LICENSES[DEFAULT_LICENSE_ID]
    chosen = LICENSES.get(value.lower())
    if chosen is None:
        raise CletError(_("error.unknown-license").format(value=value, supported=", ".join(LICENSES)))
    if wikisource and chosen.id == "cc0-1.0":
        _logger.warning(_("warning.wikisource-cc0").format(license=WIKISOURCE_LICENSE_ID))
    return chosen
