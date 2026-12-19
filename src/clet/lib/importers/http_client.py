# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Minimal HTTPS client used by the source importers."""

from __future__ import annotations

import logging
import urllib.error
import urllib.request

from clet.errors import ImporterError
from clet.i18n import I18n
from clet.version import get_version_string

logger = logging.getLogger(__name__)
t = I18n(__name__, None)
_ = t.gettranslation


def fetch(url: str, *, timeout: float = 30.0) -> bytes:
    """Downloads ``url`` with a GET request.

    Args:
        url: An ``https`` URL.
        timeout: Socket timeout in seconds.

    Returns:
        The response body.

    Raises:
        ImporterError: If the scheme is not https, or on any network or HTTP
            failure. ``status`` is set for HTTP error statuses (e.g. 404).
    """
    if not url.lower().startswith("https://"):
        raise ImporterError(_("error.not-https").format(url=url))
    request = urllib.request.Request(url, headers={"User-Agent": f"clet/{get_version_string()}"})
    logger.debug("GET %s", url)
    try:
        # Scheme validated as https above.
        with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec B310
            return response.read()
    except urllib.error.HTTPError as e:
        raise ImporterError(_("error.http-status").format(url=url, status=e.code, reason=e.reason), e.code) from e
    except (urllib.error.URLError, OSError) as e:  # TimeoutError is an OSError
        reason = e.reason if isinstance(e, urllib.error.URLError) else e
        raise ImporterError(_("error.request-failed").format(url=url, reason=reason)) from e
