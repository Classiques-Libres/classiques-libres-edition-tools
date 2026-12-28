# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Write chapter files all-or-nothing: stage in a temporary directory, then move into place."""

from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path

from clet.errors import SplitFileError
from clet.i18n import I18n

logger = logging.getLogger(__name__)
t = I18n(__name__, None)
_ = t.gettranslation


def write_chapters(output_dir: Path, rendered: list[tuple[str, str]], *, source: Path, force: bool) -> list[Path]:
    """Write ``(filename, content)`` pairs as UTF-8 with LF line breaks and no BOM.

    Either every file is written or the output directory is left as it was
    (best effort for the commit step, see the ``ponytail`` note below).

    Args:
        output_dir: Directory receiving the files; created if missing.
        rendered: ``(filename, content)`` pairs in chapter order.
        source: The file being split; it must never be overwritten.
        force: Replace targets that already exist.

    Returns:
        The written paths, in chapter order.

    Raises:
        SplitFileError: If a target is the source or exists without ``force``, or on any I/O failure.
    """
    targets = [output_dir / name for name, _content in rendered]
    for target in targets:
        if source.exists() and target.exists() and source.samefile(target):
            raise SplitFileError(_("error.is-source").format(path=target))

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise SplitFileError(_("error.output-dir").format(path=e.filename or output_dir, reason=e.strerror or e)) from e

    if not force:
        for target in targets:
            if target.exists() or target.is_symlink():
                raise SplitFileError(_("error.exists").format(path=target))

    try:
        tmp = Path(tempfile.mkdtemp(prefix=".clet-", dir=output_dir))
    except OSError as e:
        raise SplitFileError(_("error.output-dir").format(path=e.filename or output_dir, reason=e.strerror or e)) from e
    try:
        staged = [tmp / f"{i}.xhtml" for i in range(len(rendered))]
        try:
            for path, (_name, content) in zip(staged, rendered, strict=True):
                path.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))
        except OSError as e:
            raise SplitFileError(_("error.write-failed").format(path=e.filename or tmp, reason=e.strerror or e)) from e
        _commit(tmp, staged, targets)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return targets


def _commit(tmp: Path, staged: list[Path], targets: list[Path]) -> None:
    """Move staged files onto ``targets`` in order, backing up existing ones and rolling back on failure."""
    backup_dir = tmp / "backup"
    moved_in: list[Path] = []
    backups: list[tuple[Path, Path]] = []
    try:
        for i, (src, target) in enumerate(zip(staged, targets, strict=True)):
            if target.exists() or target.is_symlink():
                backup_dir.mkdir(exist_ok=True)
                backup = backup_dir / str(i)
                target.replace(backup)
                backups.append((target, backup))
            src.replace(target)
            moved_in.append(target)
    except OSError as e:
        failed_path = e.filename or tmp.parent
        for path in moved_in:
            path.unlink(missing_ok=True)
        unrestored: list[Path] = []
        for original, backup in backups:
            try:
                backup.replace(original)
            except OSError:
                unrestored.append(original)
        message = _("error.write-failed").format(path=failed_path, reason=e.strerror or e)
        if unrestored:
            # Keep the backups: move them out of the staging directory, which the caller removes.
            kept = tmp.parent / f"{tmp.name}-backup"
            try:
                backup_dir.replace(kept)
            except OSError:
                kept = backup_dir
            message += " " + _("error.not-restored").format(paths=", ".join(str(p) for p in unrestored), backup=kept)
        raise SplitFileError(message) from e
