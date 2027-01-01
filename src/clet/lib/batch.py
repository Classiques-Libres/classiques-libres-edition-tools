# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Batch steps shared by the in-place commands (``clean``, ``typogrify``).

Notes:
-----
``discover_or_report`` finds the targets and logs the missing, skipped and empty cases;
``replace_all`` writes the outputs in order and reports what was already rewritten when a write fails.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, NamedTuple

from clet.errors import BuildError, CletError, ReportedError
from clet.i18n import translator
from clet.lib.files import discover, replace_file

if TYPE_CHECKING:
    from pathlib import Path

logger = logging.getLogger(__name__)
_ = translator(__name__)


class Output(NamedTuple):
    """A planned write: the file, its new content and its content before the run."""

    path: Path
    data: bytes
    old: bytes


def discover_or_report(
    targets: list[Path], suffixes: frozenset[str], *, missing: str, no_files: str
) -> list[Path] | None:
    """Discover the files to process and log the problems found.

    Args:
        targets: Files and directories given on the command line.
        suffixes: Lower-case suffixes of the files to keep.
        missing: Error message for a missing target, with a ``{path}`` placeholder.
        no_files: Warning message logged when no file is found.

    Returns:
        The files to process, or ``None`` when there are none.

    Raises:
        ReportedError: If a target does not exist (each one is logged first).
    """
    found = discover(targets, suffixes)
    for path in found.missing:
        logger.error(missing.format(path=path))
    if found.missing:
        raise ReportedError
    for path in found.skipped:
        logger.warning(_("warning.unsupported").format(path=path))
    if not found.files:
        logger.warning(no_files)
        return None
    return found.files


def replace_all(outputs: list[tuple[Path, bytes]]) -> list[Path]:
    """Replace each file with its new content, in order, stopping at the first failure.

    Args:
        outputs: The files and their new content.

    Returns:
        The rewritten files, in order.

    Raises:
        ReportedError: If a file cannot be written; the error and the files already rewritten are logged first.
    """
    written: list[Path] = []
    for path, data in outputs:
        try:
            replace_file(path, data)
        except CletError as error:
            logger.error(str(error))
            if written:
                logger.warning(_("warning.rewritten").format(paths=", ".join(str(p) for p in written)))
            else:
                logger.warning(_("warning.none-rewritten"))
            raise ReportedError from error
        written.append(path)
    return written


def replace_or_restore(outputs: list[Output]) -> list[Path]:
    """Replace each file in order; on a failed write, restore the files already replaced.

    Args:
        outputs: The planned writes.

    Returns:
        The rewritten files, in order.

    Raises:
        BuildError: If a file cannot be written; carries the message of the failed write, after the restore.
    """
    written: list[Output] = []
    for output in outputs:
        try:
            replace_file(output.path, output.data)
        except CletError as error:
            for done in reversed(written):
                try:
                    replace_file(done.path, done.old)
                except CletError:
                    logger.warning(_("warning.not-restored").format(path=done.path))
            raise BuildError(str(error)) from error
        written.append(output)
    return [output.path for output in written]
