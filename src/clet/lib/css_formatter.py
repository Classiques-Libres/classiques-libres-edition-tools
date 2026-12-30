# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Scan and format CSS for the clean command.

Adapted from ``se clean`` in Standard Ebooks tools (https://github.com/standardebooks/tools).
The scanner is a small stdlib pass: it recognizes comments, strings, ``url()``, escapes, braces,
semicolons and parentheses/brackets depth, and keeps selectors and values as text.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING

from clet.errors import CleanError
from clet.i18n import translator
from clet.lib.xml_io import XML_WHITESPACE

if TYPE_CHECKING:
    from pathlib import Path

logger = logging.getLogger(__name__)
_ = translator(__name__)

# Characters that need individual handling; everything else is copied as plain text.
_SPECIAL = re.compile(r"[/\"'\\()\[\]{};uU]")


@dataclass(frozen=True)
class Comment:
    """A comment met where no item is in progress.

    Attributes:
        text: The text between ``/*`` and ``*/``, verbatim.
    """

    text: str


@dataclass(frozen=True)
class Statement:
    """A declaration or an at-rule statement, without its ``;``.

    Attributes:
        text: The statement text, stripped of XML whitespace at both ends.
    """

    text: str


@dataclass(frozen=True)
class Rule:
    """A block: a qualified rule or an at-rule with a ``{ }`` body.

    Attributes:
        prelude: The text before ``{``, stripped.
        children: The items of the block, in source order.
    """

    prelude: str
    children: list[Item]


type Item = Comment | Statement | Rule


def _scan_string(text: str, start: int) -> int:
    """Find the end of a string.

    Args:
        text: The CSS text.
        start: Index of the opening quote.

    Returns:
        The index after the closing quote, or -1 at an unescaped LF or at end of file.
    """
    quote = text[start]
    i = start + 1
    n = len(text)
    while i < n:
        char = text[i]
        if char == quote:
            return i + 1
        if char == "\n":
            return -1
        if char == "\\":
            i += 3 if text.startswith("\r\n", i + 1) else 2
        else:
            i += 1
    return -1


def _is_name_char(char: str) -> bool:
    """Tell whether a character can be part of a CSS identifier."""
    return char.isalnum() or char in "-_" or ord(char) > 127


def parse_css(text: str, *, path: Path | str = "") -> list[Item]:
    """Parse CSS into comments, statements and rules.

    Args:
        text: The CSS text.
        path: The file name, used in error messages.

    Returns:
        The top-level items in source order. Empty statements are dropped.

    Raises:
        CleanError: On an unterminated comment or string, a ``}`` with no open block, or a
            ``{`` still open at the end of the text.
    """
    root: list[Item] = []
    items = root
    open_rules: list[tuple[list[Item], str, int]] = []  # (parent items, prelude, line of "{")
    buf: list[str] = []
    depth = 0
    line = 1
    i = 0
    n = len(text)

    def fail(reason: str, at: int) -> CleanError:
        return CleanError(_("error.css").format(path=path, line=at, reason=_(reason)))

    def flush() -> None:
        statement = "".join(buf).strip(XML_WHITESPACE)
        buf.clear()
        if statement:
            items.append(Statement(statement))

    while i < n:
        match = _SPECIAL.search(text, i)
        end = match.start() if match else n
        if end > i:
            chunk = text[i:end]
            buf.append(chunk)
            line += chunk.count("\n")
            i = end
            if i >= n:
                break
        char = text[i]
        if char == "/":
            if not text.startswith("/*", i):
                buf.append(char)
                i += 1
                continue
            close = text.find("*/", i + 2)
            if close < 0:
                raise fail("reason.unterminated-comment", line)
            if "".join(buf).strip(XML_WHITESPACE):
                buf.append(text[i : close + 2])
            else:
                buf.clear()
                items.append(Comment(text[i + 2 : close]))
            line += text.count("\n", i, close)
            i = close + 2
        elif char in "\"'":
            close = _scan_string(text, i)
            if close < 0:
                raise fail("reason.unterminated-string", line)
            buf.append(text[i:close])
            line += text.count("\n", i, close)
            i = close
        elif char == "\\":
            buf.append(text[i : i + 2])
            line += text.count("\n", i, i + 2)
            i += 2
        elif char in "uU":
            if text[i : i + 4].lower() == "url(" and (i == 0 or not _is_name_char(text[i - 1])):
                k = i + 4
                while k < n and text[k] in XML_WHITESPACE:
                    k += 1
                if k < n and text[k] in "\"'":
                    # Quoted argument: the string and ")" are handled by the main loop.
                    buf.append(text[i : i + 4])
                    depth += 1
                    i += 4
                    continue
                while k < n and text[k] != ")":
                    k += 2 if text[k] == "\\" else 1
                close = min(k + 1, n)
                buf.append(text[i:close])
                line += text.count("\n", i, close)
                i = close
            else:
                buf.append(char)
                i += 1
        else:
            i += 1
            if char in "([":
                depth += 1
                buf.append(char)
            elif char in ")]":
                depth = max(0, depth - 1)
                buf.append(char)
            elif depth > 0:
                buf.append(char)
            elif char == "{":
                prelude = "".join(buf).strip(XML_WHITESPACE)
                buf.clear()
                open_rules.append((items, prelude, line))
                items = []
            elif char == "}":
                if not open_rules:
                    raise fail("reason.unexpected-brace", line)
                flush()
                parent, prelude, _line = open_rules.pop()
                parent.append(Rule(prelude, items))
                items = parent
            else:  # ";"
                flush()

    if open_rules:
        raise fail("reason.unclosed-brace", open_rules[-1][2])
    flush()
    return root


# Atomic text: strings, comments, unquoted url(), escapes. Never altered or split.
_ATOMIC = r"""
    "(?:[^"\\\n]|\\.)*" | '(?:[^'\\\n]|\\.)*' | /\*.*?\*/
    | (?<![\w-])url\([ \t\r\n]*[^"' \t\r\n)][^)]*\)
    | \\.
"""
_FLAGS = re.IGNORECASE | re.DOTALL | re.VERBOSE
_ATOM = re.compile(_ATOMIC + r" | [ \t\r\n]+", _FLAGS)
_TOKEN = re.compile(_ATOMIC + " | .", _FLAGS)
_IMPORTANT = re.compile(r"[ \t\r\n]*![ \t\r\n]*important$", re.IGNORECASE)


def _collapse(text: str) -> str:
    """Replace XML whitespace runs by one space outside atomic text, then strip both ends."""
    return _ATOM.sub(lambda m: " " if m[0][0] in XML_WHITESPACE else m[0], text).strip(XML_WHITESPACE)


def _top_level(text: str, char: str) -> list[int]:
    """Find the indexes of ``char`` outside strings, ``url()``, comments, escapes and brackets."""
    found: list[int] = []
    depth = 0
    for m in _TOKEN.finditer(text):
        token = m[0]
        if token in "([":  # nosec B105 - CSS bracket, not a password
            depth += 1
        elif token in ")]":  # nosec B105 - CSS bracket, not a password
            depth = max(0, depth - 1)
        elif token == char and depth == 0:
            found.append(m.start())
    return found


def _declaration(text: str, indent: str) -> str:
    """Format a declaration or an at-rule statement as one line ending with ``;``."""
    colons = [] if text.startswith("@") else _top_level(text, ":")
    if not colons:
        return f"{indent}{_collapse(text)};"
    name = _collapse(text[: colons[0]])
    if not name.startswith("--"):
        name = name.lower()
    value = _collapse(text[colons[0] + 1 :])
    important = ""
    if match := _IMPORTANT.search(value):
        value = value[: match.start()]
        important = " !important"
    return f"{indent}{name}: {value}{important};"


def _block(items: list[Item], depth: int) -> list[str]:
    """Format the items of a block (or the top level) as lines."""
    indent = "\t" * depth
    lines: list[str] = []
    comments: list[str] = []
    previous: bool | None = None  # None: nothing emitted yet; else whether the previous group was a declaration

    def add_group(group: list[str], is_declaration: bool) -> None:
        nonlocal previous
        if previous is not None and not (previous and is_declaration):
            lines.append("")
        lines.extend(group)
        previous = is_declaration

    for item in items:
        if isinstance(item, Comment):
            comments.append(f"{indent}/* {item.text.strip(XML_WHITESPACE)} */")
            continue
        if isinstance(item, Statement):
            body = [_declaration(item.text, indent)]
            is_declaration = not item.text.startswith("@")
        else:
            body = _rule(item, depth)
            is_declaration = False
        add_group(comments + body, is_declaration)
        comments = []
    if comments:
        outer = "\t" * max(0, depth - 1)
        add_group([outer + c[len(indent) :] for c in comments], False)
    return lines


def _rule(rule: Rule, depth: int) -> list[str]:
    """Format a block rule: its prelude, its children and its closing brace."""
    indent = "\t" * depth
    if rule.prelude.startswith("@"):
        head = [f"{indent}{_collapse(rule.prelude)} {{"]
    else:
        cuts = [-1, *_top_level(rule.prelude, ","), len(rule.prelude)]
        parts = [_collapse(rule.prelude[a + 1 : b]) for a, b in pairwise(cuts)]
        head = [f"{indent}{p}," for p in parts[:-1]]
        head.append(f"{indent}{parts[-1]} {{" if parts[-1] else f"{indent}{{")
    return [*head, *_block(rule.children, depth + 1), f"{indent}}}"]


def format_css(text: str, *, path: Path | str = "") -> str:
    """Format CSS in the house style.

    Args:
        text: The CSS text.
        path: The file name, used in error messages.

    Returns:
        The formatted CSS, ending with one LF; one LF alone for whitespace-only input.

    Raises:
        CleanError: As ``parse_css``.
    """
    return "\n".join(_block(parse_css(text, path=path), 0)) + "\n"
