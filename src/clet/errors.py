# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Exception types raised by the Classiques Libres Edition Tools."""


class CletError(Exception):
    """Raised on any unrecoverable failure; message is user-facing."""


class ReportedError(CletError):
    """Raised after the messages were logged; the command exits 1 silently."""


class ImporterError(CletError):
    """Download, HTTP, timeout or content failure while importing a source.

    Attributes:
        status: HTTP status code when the failure is an HTTP error, else None.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        """Initializes the error with a message and an optional HTTP status."""
        super().__init__(message)
        self.status = status


class UnsupportedSourceError(CletError):
    """Bad scheme or host in --source-url."""


class SplitFileError(CletError):
    """Unreadable input, unsplittable content or write failure in split-file."""


class CleanError(CletError):
    """Unreadable, malformed or unwritable file in clean; message is user-facing."""


class TypogrifyError(CletError):
    """Typographer failure while rewriting a parsed document in typogrify."""


class SemanticateError(CletError):
    """Unsupported ``epub`` prefix or rejected text assignment in semanticate."""


class InteractiveReplaceError(CletError):
    """Bad pattern or template, unreadable file or write failure in interactive-replace."""


class BuildError(CletError):
    """Unreadable or inconsistent project, or unusable content, in a build-* command."""


def os_reason(error: OSError) -> str:
    """Returns the user-facing reason of an OS error: its `strerror`, else its full text."""
    return error.strerror or str(error)
