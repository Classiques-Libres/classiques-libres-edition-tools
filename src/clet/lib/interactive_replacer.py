# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Search, decision and splicing logic for the ``interactive-replace`` command.

Notes:
-----
Adapted from ``se interactive-replace`` of Standard Ebooks tools
(https://github.com/standardebooks/tools, ``se/commands/interactive_replace.py``). Matches are found once on the
file text as read, decisions only select which of them are replaced, and the new text is spliced in one pass.
"""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

from clet.errors import CleanError, InteractiveReplaceError
from clet.i18n import translator
from clet.lib.files import read_text, replace_file

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path
    from typing import TextIO

_ = translator(__name__)

ANSWERS = ("y", "n", "a", "r", "q")
CONTEXT_LIMIT = 60
ANSI = ("\x1b[7m", "\x1b[0m")
TEXT = ("[[", "]]")
_VISIBLE = str.maketrans({"\u00a0": "⍽", "\u202f": "⎵", "\t": "→"})
_BOM = b"\xef\xbb\xbf"


def compile_pattern(regex: str, template: str, flags: re.RegexFlag) -> re.Pattern[str]:
    """Compile a pattern and check that a replacement template is valid for it.

    Args:
        regex: The regular expression.
        template: The replacement template, in ``re`` syntax.
        flags: The ``re`` flags.

    Returns:
        The compiled pattern.

    Raises:
        InteractiveReplaceError: If the regex or the template is invalid.
    """
    try:
        pattern = re.compile(regex, flags)
    except re.error as e:
        raise InteractiveReplaceError(_("error.regex").format(reason=e.msg, position=e.pos)) from e
    try:
        # Substituting into "" compiles the template against the pattern's groups, whether or not anything matches.
        pattern.sub(template, "")
    except (re.error, IndexError) as e:
        raise InteractiveReplaceError(_("error.template").format(reason=str(e))) from e
    return pattern


def read_file(path: Path) -> tuple[str, bool]:
    """Read a file as strict UTF-8.

    Args:
        path: The file.

    Returns:
        The text without its byte order mark, and whether the file started with one.

    Raises:
        InteractiveReplaceError: If the file cannot be read or is not valid UTF-8.
    """
    text, data = read_text(path, error=InteractiveReplaceError, ns=__name__)
    return text, data.startswith(_BOM)


def write_file(path: Path, text: str, *, bom: bool) -> None:
    """Replace a file atomically with UTF-8 text.

    Args:
        path: The file.
        text: The new text, without a byte order mark.
        bom: Whether to write a leading byte order mark.

    Raises:
        InteractiveReplaceError: If the file cannot be written.
    """
    try:
        replace_file(path, (("\ufeff" if bom else "") + text).encode("utf-8"))
    except CleanError as e:
        raise InteractiveReplaceError(str(e)) from e


def decide(total: int, ask: Callable[[int], str]) -> tuple[list[bool], str | None]:
    """Collect one decision per match, letting ``a``, ``r`` and ``q`` settle the rest.

    Args:
        total: The number of matches.
        ask: Returns the answer (one of ``ANSWERS``) for the match at the given index. May raise
            ``KeyboardInterrupt``.

    Returns:
        The accepted flags (always ``total`` long) and the stop reason: ``None`` to continue with the next file,
        ``"q"`` to quit, ``"interrupt"`` after a ``KeyboardInterrupt``.
    """
    accepted: list[bool] = []
    for k in range(total):
        try:
            answer = ask(k)
        except KeyboardInterrupt:
            answer = "interrupt"
        if answer in ("y", "n"):
            accepted.append(answer == "y")
            continue
        accepted += [answer == "a"] * (total - k)
        return accepted, answer if answer in ("q", "interrupt") else None
    return accepted, None


def apply_decisions(
    text: str, matches: Sequence[re.Match[str]], expansions: Sequence[str], accepted: Sequence[bool]
) -> str:
    """Build the new text by replacing each accepted match with its expansion.

    Args:
        text: The text the matches were found in.
        matches: The matches, in order.
        expansions: The replacement of each match.
        accepted: Whether each match is replaced.

    Returns:
        The new text.
    """
    parts: list[str] = []
    last = 0
    for match, expansion, accept in zip(matches, expansions, accepted, strict=True):
        parts.append(text[last : match.start()])
        parts.append(expansion if accept else match.group())
        last = match.end()
    parts.append(text[last:])
    return "".join(parts)


def render_match(
    text: str, match: re.Match[str], expansion: str, *, index: int, total: int, markers: tuple[str, str]
) -> str:
    """Render the location line and the original and replacement lines of a match.

    Args:
        text: The text the match was found in.
        match: The match.
        expansion: The replacement of the match.
        index: The 1-based number of the match in the file.
        total: The number of matches in the file.
        markers: The opening and closing markers put around the match and its replacement.

    Returns:
        The display, every line ending in a newline.
    """
    start, end = match.span()
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end - 1 if end > start else start)
    if line_end < 0:
        line_end = len(text)
    before = text[line_start:start]
    after = text[end:line_end].removesuffix("\r") if end <= line_end else ""
    if len(before) > CONTEXT_LIMIT:
        before = "…" + before[-CONTEXT_LIMIT:]
    if len(after) > CONTEXT_LIMIT:
        after = after[:CONTEXT_LIMIT] + "…"
    first = text.count("\n", 0, start) + 1
    out = [_("location").format(line=first, index=index, total=total)]
    for sign, middle in (("-", match.group()), ("+", expansion)):
        shown = (before + markers[0] + middle + markers[1] + after).split("\n")
        out.extend(
            f"{sign}{first + n:>5} | {line.removesuffix(chr(13)).translate(_VISIBLE)}" for n, line in enumerate(shown)
        )
    return "\n".join(out) + "\n"


def markers_for(stream: TextIO) -> tuple[str, str]:
    """Choose ANSI markers for a terminal without ``NO_COLOR``, text markers otherwise.

    Args:
        stream: The output stream.

    Returns:
        The opening and closing markers.
    """
    return ANSI if stream.isatty() and not os.environ.get("NO_COLOR") else TEXT


def write_out(stream: TextIO, text: str) -> None:
    """Write text and flush, replacing characters the stream cannot encode with escapes.

    Args:
        stream: The output stream.
        text: The text.
    """
    encoding = getattr(stream, "encoding", None) or "utf-8"
    stream.write(text.encode(encoding, "backslashreplace").decode(encoding))
    stream.flush()


def read_answer(stdin: TextIO, stdout: TextIO) -> str:
    """Prompt until a valid answer is read; end of input counts as ``q``.

    Args:
        stdin: The input stream.
        stdout: The output stream.

    Returns:
        One of ``ANSWERS``.
    """
    write_out(stdout, _("prompt"))
    while line := stdin.readline():
        answer = line.strip().lower()
        if answer in ANSWERS:
            return answer
        write_out(stdout, _("invalid-answer") + "\n" + _("prompt"))
    return "q"
