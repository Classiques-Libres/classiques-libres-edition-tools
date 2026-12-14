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
from typing import TYPE_CHECKING

from clet.errors import CletError
from clet.i18n import I18n

if TYPE_CHECKING:
    from collections.abc import Mapping

_logger = logging.getLogger(__name__)
t = I18n(__name__, None)
_ = t.gettranslation

DEFAULT_LICENSE_ID = "cc-by-sa-4.0"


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


@dataclass(frozen=True)
class LicenseRules:
    """Source-specific default and warnings for explicitly selected licenses.

    Attributes:
        default: Supported lowercase license ID to use when none is specified.
        default_message: Optional informational message when the default is used.
        warnings: Optional messages keyed by lowercase license ID.
    """

    default: str
    default_message: str | None = None
    warnings: Mapping[str, str] | None = None


def select_license(value: str | None, rules: LicenseRules | None = None) -> License:
    """Pick the license for a draft.

    Without ``value``, use the source's default or ``cc-by-sa-4.0``. Source
    rules may also provide a message for the default and warnings for choices.

    Args:
        value: The ``--license`` value, matched case-insensitively, or None.
        rules: License rules supplied by the source importer, if any.

    Returns:
        The selected license.

    Raises:
        CletError: If the selected or default license is not supported.
    """
    if value is None:
        default = rules.default if rules else DEFAULT_LICENSE_ID
        chosen = LICENSES.get(default)
        if chosen is None:
            raise CletError(_("error.unknown-license").format(value=default, supported=", ".join(LICENSES)))
        if rules and rules.default_message:
            _logger.info(rules.default_message)
        return chosen
    chosen = LICENSES.get(value.lower())
    if chosen is None:
        raise CletError(_("error.unknown-license").format(value=value, supported=", ".join(LICENSES)))
    if rules and rules.warnings and chosen.id in rules.warnings:
        _logger.warning(rules.warnings[chosen.id])
    return chosen
