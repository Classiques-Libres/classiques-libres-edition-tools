# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""File handling for the ``clean``, ``typogrify`` and ``split-file`` commands.

Notes:
-----
This module holds target discovery (``discover``), strict UTF-8 reading (``read_text``) and atomic file
replacement (``replace_file``).
"""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from clet.errors import CleanError, CletError, os_reason
from clet.i18n import translator

_ = translator(__name__)

SUPPORTED_SUFFIXES = frozenset({".xhtml", ".svg", ".opf", ".ncx", ".xml", ".css"})


@dataclass(frozen=True)
class Discovery:
    """The result of target discovery.

    Attributes:
        files: Resolved, unique Supported_Files in ascending order.
        missing: Targets that do not exist, as given.
        skipped: File Targets that are not Supported_Files, as given.
    """

    files: list[Path]
    missing: list[Path]
    skipped: list[Path]


def discover(targets: list[Path], suffixes: frozenset[str] = SUPPORTED_SUFFIXES) -> Discovery:
    """Find the files to clean.

    Args:
        targets: Files and directories given on the command line.
        suffixes: Lower-case suffixes of the files to keep.

    Returns:
        The files to clean, the missing Targets and the unsupported file Targets.
    """
    found: set[Path] = set()
    missing: list[Path] = []
    skipped: list[Path] = []
    for target in targets:
        if not target.exists() and not target.is_symlink():
            missing.append(target)
        elif target.is_dir():
            for root, dirnames, filenames in target.walk():
                dirnames[:] = [name for name in dirnames if not name.startswith(".")]
                found.update((root / name).resolve() for name in filenames if Path(name).suffix.lower() in suffixes)
        elif target.suffix.lower() in suffixes:
            found.add(target.resolve())
        else:
            skipped.append(target)
    return Discovery(sorted(found), missing, skipped)


def read_text(path: Path, *, error: type[CletError] = CleanError, ns: str = __name__) -> tuple[str, bytes]:
    """Read a file as strict UTF-8, without newline translation and without a leading BOM.

    Args:
        path: The file.
        error: The exception class raised on failure.
        ns: The locale namespace of the messages; it must define ``error.file-missing``, ``error.not-a-file``,
            ``error.read {path} {reason}`` and ``error.invalid-utf8 {path}`` (``{offset}`` optional).

    Returns:
        The text and the raw bytes.

    Raises:
        CletError: ``error``, if the file is missing, not a regular file, unreadable or not valid UTF-8.
    """
    if not path.exists():
        raise error(_("error.file-missing", ns=ns).format(path=path))
    if not path.is_file():
        raise error(_("error.not-a-file", ns=ns).format(path=path))
    try:
        data = path.read_bytes()
    except OSError as e:
        raise error(_("error.read", ns=ns).format(path=path, reason=os_reason(e))) from e
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise error(_("error.invalid-utf8", ns=ns).format(path=path, offset=e.start)) from e
    return text.removeprefix("\ufeff"), data


def replace_file(path: Path, data: bytes) -> None:
    """Replace a file atomically, keeping its permissions.

    Args:
        path: The file.
        data: The new content.

    Raises:
        CleanError: If the file cannot be written.
    """
    # ponytail: a process killed between mkstemp and replace leaves a stray temp file next to the target.
    # Upgrade path: none needed unless that matters; the temp name starts with "." so discovery skips it.
    temp: Path | None = None
    try:
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        temp = Path(name)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        shutil.copymode(path, temp)
        temp.replace(path)
    except OSError as error:
        if temp is not None:
            temp.unlink(missing_ok=True)
        raise CleanError(_("error.write").format(path=path, reason=os_reason(error))) from error
