# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Split and render chapter files for the split-file command.

Adapted from ``se split-file`` in Standard Ebooks tools (https://github.com/standardebooks/tools).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import TYPE_CHECKING

from clet.errors import SplitFileError
from clet.i18n import translator
from clet.lib.language import is_valid_language_tag

if TYPE_CHECKING:
    from collections.abc import Iterable

logger = logging.getLogger(__name__)
_ = translator(__name__)

SPLIT_MARKER = "<!--clet:file-split-->"


@dataclass(frozen=True)
class Chapter:
    """One chapter to write.

    Attributes:
        number: The chapter number.
        chapter_id: The chapter id (the filename without ``.xhtml``).
        filename: The filename-format with ``%n`` substituted.
        text: The chapter text, verbatim.
        numeral: The chapter number as an upper-case Roman numeral.
    """

    number: int
    chapter_id: str
    filename: str
    text: str
    numeral: str


class _RootFound(Exception):  # noqa: N818
    """Raised by `_HtmlRootParser` to stop parsing at the first ``html`` start tag."""


class _HtmlRootParser(HTMLParser):
    """Record the attributes of the first ``html`` start tag, then stop."""

    def __init__(self) -> None:
        """Initialize with no recorded attributes."""
        super().__init__()
        self.attrs: dict[str, str | None] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record the attributes of ``html`` and stop parsing."""
        if tag == "html":
            self.attrs = dict(attrs)
            raise _RootFound


def detect_language(text: str) -> str | None:
    """Return the root ``html`` element's ``xml:lang``, else ``lang``, when well formed.

    Args:
        text: The source text.

    Returns:
        The first valid language tag, or None if there is no ``html`` element or no valid value.
    """
    parser = _HtmlRootParser()
    try:
        parser.feed(text)
        parser.close()
    except _RootFound:
        pass
    for name in ("xml:lang", "lang"):
        value = parser.attrs.get(name)
        if value and is_valid_language_tag(value):
            return value
    return None


def split_into_chapters(text: str) -> list[str]:
    """Cut ``text`` at each ``SPLIT_MARKER`` into chapter texts.

    A marker alone on its line also drops that line's trailing LF or CRLF. A whitespace-only
    leading or trailing part is dropped. All other characters, CR included, are kept verbatim.

    Args:
        text: The text to split.

    Returns:
        The chapter texts, in document order. A text without marker yields one segment.

    Raises:
        SplitFileError: If the text is whitespace-only, or a part between two markers is
            whitespace-only (the message names the line of the second marker).
    """
    parts: list[str] = []
    marker_lines: list[int] = []
    start = 0
    pos = text.find(SPLIT_MARKER)
    while pos >= 0:
        end = pos + len(SPLIT_MARKER)
        parts.append(text[start:pos])
        marker_lines.append(text.count("\n", 0, pos) + 1)
        newline = text.find("\n", end)
        line_end = len(text) if newline < 0 else newline
        lone = not text[text.rfind("\n", 0, pos) + 1 : pos].strip() and not text[end:line_end].strip()
        start = newline + 1 if lone and newline >= 0 else end
        pos = text.find(SPLIT_MARKER, start)
    parts.append(text[start:])

    # parts[i] (0 < i < last) ends at marker i, whose line is marker_lines[i].
    last = len(parts) - 1
    for i in range(1, last):
        if not parts[i].strip():
            raise SplitFileError(_("error.empty-chapter").format(line=marker_lines[i]))
    segments = [p for i, p in enumerate(parts) if 0 < i < last or p.strip()]
    if not segments:
        raise SplitFileError(_("error.empty-text"))
    return segments


def split_at_ids(text: str, ids: list[str]) -> list[str]:
    """Cut ``text`` at the start tag carrying each id, in order.

    Args:
        text: The text to split.
        ids: The ``id`` values of the first tag of every chapter, in document order.

    Returns:
        One chapter text per id, verbatim.

    Raises:
        SplitFileError: If an id is not found after the previous one.

    Text before the first id (such as a document header) is dropped, with a warning.
    """
    starts: list[int] = []
    pos = 0
    for chapter_id in ids:
        pattern = rf"<[A-Za-z][^<>]*?\sid\s*=\s*([\"']){re.escape(chapter_id)}\1[^<>]*>"
        match = re.compile(pattern).search(text, pos)
        if match is None:
            raise SplitFileError(_("error.id-not-found").format(id=chapter_id))
        starts.append(match.start())
        pos = match.end()
    if text[: starts[0]].strip():
        logger.warning(_("warning.text-before-first-id").format(id=ids[0]))
    return [text[a:b] for a, b in zip(starts, [*starts[1:], len(text)], strict=True)]


_TAG = re.compile(
    r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<[?!][^>]*>"
    r"|<(/?)([A-Za-z][^\s/>]*)((?:\"[^\"]*\"|'[^']*'|[^>\"'])*)>",
    re.DOTALL,
)
_VOID = frozenset(
    ["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"]
)
_TEMPLATE_TAGS = frozenset(("html", "body"))  # the chapter template already supplies these


def balance_tags(text: str) -> str:
    """Make the tags of a chapter fragment balanced, without removing any content.

    Cutting a document at markers leaves fragments with elements that open and are never closed,
    or close without being opened. This drops the ``html`` and ``body`` tags (the chapter template
    provides them), drops closing tags that match no open element, and appends the missing closing
    tags at the end. A closing tag that matches an outer element first closes the elements
    left open inside it. Text, comments and void or self-closing elements are untouched.

    Args:
        text: A chapter fragment.

    Returns:
        The fragment with balanced tags.
    """
    out: list[str] = []
    stack: list[str] = []
    pos = 0
    for m in _TAG.finditer(text):
        out.append(text[pos : m.start()])
        pos = m.end()
        closing, raw, rest = m.groups()
        if raw is None:  # comment, CDATA, declaration or processing instruction
            out.append(m.group())
            continue
        name = raw.lower()
        if name in _TEMPLATE_TAGS:
            continue
        if closing:
            if name not in stack:
                continue
            while stack[-1] != name:
                out.append(f"</{stack.pop()}>")
            stack.pop()
        elif name not in _VOID and not rest.rstrip().endswith("/"):
            stack.append(name)
        out.append(m.group())
    out.append(text[pos:])
    out.extend(f"</{name}>" for name in reversed(stack))
    return "".join(out)


_ROMAN_TABLE = (
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)


def to_roman(number: int) -> str:
    """Return the upper-case Roman numeral of ``number``.

    Args:
        number: An integer from 1 to 3999.

    Returns:
        The numeral in subtractive notation.

    Raises:
        SplitFileError: If ``number`` is outside 1..3999.
    """
    if not 1 <= number <= 3999:
        raise SplitFileError(_("error.number-out-of-range").format(number=number))
    parts: list[str] = []
    for value, numeral in _ROMAN_TABLE:
        count, number = divmod(number, value)
        parts.append(numeral * count)
    return "".join(parts)


def plan_chapters(segments: list[str], start_at: int, filenames: Iterable[str]) -> list[Chapter]:
    """Number the segments from ``start_at`` and pair each with the next filename.

    Args:
        segments: The chapter texts, in document order.
        start_at: The number of the first chapter.
        filenames: The filenames, in document order; it may be longer than ``segments``
            (for example an endless generator), extra names are not used.

    Returns:
        One `Chapter` per segment, in document order; the id is the filename without ``.xhtml``.

    Raises:
        SplitFileError: If any chapter number is outside 1..3999 (raised by `to_roman`).
    """
    return [
        Chapter(number, filename.removesuffix(".xhtml"), filename, text, to_roman(number))
        for number, (filename, text) in enumerate(zip(filenames, segments, strict=False), start=start_at)
    ]


_PLACEHOLDER = re.compile(r"\{\{([A-Z]+)\}\}")


def render_chapter(template: str, chapter: Chapter, language: str) -> str:
    """Fill a chapter template in a single substitution pass.

    Replaces ``{{LANGUAGE}}``, ``{{ID}}``, ``{{NUMBER}}``, ``{{NUMERAL}}`` and ``{{TEXT}}``.
    Other ``{{NAME}}`` tokens are left unchanged, and inserted text is never rescanned.

    Args:
        template: The chapter template.
        chapter: The chapter to render.
        language: The book language tag.

    Returns:
        The rendered XHTML.
    """
    values = {
        "LANGUAGE": language,
        "ID": chapter.chapter_id,
        "NUMBER": str(chapter.number),
        "NUMERAL": chapter.numeral,
        "TEXT": chapter.text,
    }
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), template)
