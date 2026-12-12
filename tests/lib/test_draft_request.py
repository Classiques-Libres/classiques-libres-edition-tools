# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.draft_request."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from clet.errors import ReportedError
from clet.lib.draft_request import DraftRequest
from clet.lib.gutenberg_importer import _flip_author  # pyright: ignore[reportPrivateUsage]
from clet.lib.importer import SourceKind

GUTENBERG = "http://www.gutenberg.org/ebooks/42"


def _opts(**over: Any) -> dict[str, Any]:  # pyright: ignore[reportExplicitAny]
    base: dict[str, Any] = {  # pyright: ignore[reportExplicitAny]
        "author": ["Victor Hugo"],
        "title": "Les Misérables",
        "language": "fr",
        "translator": None,
        "illustrator": None,
        "email": None,
        "source_url": None,
        "license": None,
        "output_dir": Path(),
        "force": False,
    }
    return base | over


def test_valid_request() -> None:
    """A valid request keeps the values and the default license."""
    req = DraftRequest.from_options(**_opts())
    assert req.authors == ("Victor Hugo",)
    assert req.license.id == "cc0-1.0"
    assert req.source is None


def test_gutenberg_makes_author_and_title_optional() -> None:
    """Gutenberg sources may omit author and title; the URL is upgraded to https."""
    req = DraftRequest.from_options(**_opts(author=None, title=None, source_url=GUTENBERG))
    assert req.source is not None
    assert req.source[0] is SourceKind.GUTENBERG
    assert req.source[1].startswith("https://")


def test_every_problem_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    """All problems are logged in one run before ReportedError."""
    with caplog.at_level(logging.ERROR), pytest.raises(ReportedError):
        DraftRequest.from_options(
            **_opts(author=["  "], title="!!!", language="x1", email=" ", license="mit", source_url="ftp://x/y")
        )
    text = " ".join(r.getMessage() for r in caplog.records)
    for needle in ("--author", "--title", "'x1'", "--email", "cc0-1.0", "ftp://x/y"):
        assert needle in text


def test_missing_required_named(caplog: pytest.LogCaptureFixture) -> None:
    """Missing author, title and language are each named."""
    with caplog.at_level(logging.ERROR), pytest.raises(ReportedError):
        DraftRequest.from_options(**_opts(author=None, title=None, language=None))
    text = " ".join(r.getMessage() for r in caplog.records)
    assert all(o in text for o in ("--author", "--title", "--language"))


def test_flip_author_ignores_dates() -> None:
    """Dates in the second field are not used as a given name."""
    assert _flip_author("Voltaire, 1694-1778") == "Voltaire"
    assert _flip_author("Hugo, Victor, 1802-1885") == "Victor Hugo"


_REQUIRED = {"author": "--author", "title": "--title", "language": "--language"}
_SUBSETS = [[k for i, k in enumerate(_REQUIRED) if mask >> i & 1] for mask in range(1, 8)]  # the 7 non-empty subsets
_BLANKS = {"author": [None, [], ["  "]], "title": [None, "", "   "], "language": [None, "", "  "]}


@pytest.mark.parametrize("variant", range(3))
@pytest.mark.parametrize("subset", _SUBSETS, ids="+".join)
def test_validation_errors_create_nothing_and_name_every_problem(
    subset: list[str], variant: int, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Missing or blank required options are all named, and nothing is written."""
    # Feature: create-draft-command, Property 6: Validation errors create nothing and name every problem
    # Validates: Requirements 1.2, 1.3, 2.2, 2.3, 8.7
    bad = {k: _BLANKS[k][variant] for k in subset}
    with caplog.at_level(logging.ERROR), pytest.raises(ReportedError):
        DraftRequest.from_options(**_opts(output_dir=tmp_path, **bad))
    text = " ".join(r.getMessage() for r in caplog.records)
    assert all(_REQUIRED[k] in text for k in subset)
    assert not any(_REQUIRED[k] in text for k in _REQUIRED if k not in subset)
    assert list(tmp_path.iterdir()) == []


def test_valid_email_is_accepted() -> None:
    """A non-blank, non-sluggable option (the email) passes validation."""
    assert DraftRequest.from_options(**_opts(email="a@b.fr")).email == "a@b.fr"
