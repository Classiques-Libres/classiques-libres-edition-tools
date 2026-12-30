# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""A string whose characters remember the text node, language and ``sup`` flag they belong to.

Rule_Sets apply ordinary ``re`` patterns through :meth:`TrackedText.sub`, which rebuilds the
metadata of each replacement, so that the edited text can be written back to the XML nodes.

This module imports nothing from the typography registry (the registry imports it).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable

SUP_START = "\x02"
SUP_END = "\x03"
_URL_TOKEN = re.compile(r"[^ \t\r\n\x00\x01]+")
_URL_START = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://|www\.")
_EMAIL = re.compile(r"[^\W_]@[^\W_]")


class Meta(NamedTuple):
    """Metadata of one character of a :class:`TrackedText`.

    Attributes:
        owner: Index of the source text node, or -1 for sentinels.
        lang: Registry key of the character's language, or None (unregistered language,
            URL token, sentinel).
        sup: True when the character belongs to a ``sup`` element to insert.
    """

    owner: int
    lang: str | None
    sup: bool


def _decode(replacement: str) -> list[tuple[str, bool]]:
    """Split a replacement into (character, sup) pairs, consuming the sup markers."""
    out: list[tuple[str, bool]] = []
    sup = False
    for char in replacement:
        if char == SUP_START:
            sup = True
        elif char == SUP_END:
            sup = False
        else:
            out.append((char, sup))
    return out


class TrackedText:
    """Text with per-character :class:`Meta`, edited by regular-expression substitution.

    Invariant: owners of characters with ``owner >= 0`` are non-decreasing in text order.

    Attributes:
        text: The current text.
        meta: One :class:`Meta` per character of ``text``.
        active: Registry key of the Rule_Set being applied.
    """

    def __init__(self, text: str, meta: list[Meta], active: str | None = None) -> None:
        """Create a tracked text.

        Args:
            text: The text.
            meta: One Meta per character of ``text``.
            active: Registry key of the Rule_Set being applied.
        """
        self.text = text
        self.meta = meta
        self.active = active

    @classmethod
    def from_parts(cls, parts: list[tuple[str, int, str | None]]) -> TrackedText:
        """Concatenate ``(string, owner, lang)`` parts and mark URL tokens as language-less.

        Args:
            parts: Strings with their owner index and language key.

        Returns:
            The tracked text, with ``lang = None`` on every character of each URL token.
        """
        text = "".join(part for part, _owner, _lang in parts)
        meta = [Meta(owner, lang, False) for part, owner, lang in parts for _ in part]
        for token in _URL_TOKEN.finditer(text):
            word = token.group()
            if _URL_START.match(word) or _EMAIL.search(word):
                for i in range(token.start(), token.end()):
                    meta[i] = meta[i]._replace(lang=None)
        return cls(text, meta)

    @classmethod
    def from_string(cls, text: str, lang: str) -> TrackedText:
        """Build a one-node tracked text, ready for the Rule_Set of ``lang``.

        Args:
            text: The text.
            lang: Registry key of its language, also used as ``active``.

        Returns:
            The tracked text, with ``active`` set to ``lang``.
        """
        tracked = cls.from_parts([(text, 0, lang)])
        tracked.active = lang
        return tracked

    def count(self, char: str) -> int:
        """Count the occurrences of ``char`` in the active language.

        Args:
            char: The character to count.

        Returns:
            The number of occurrences whose language is ``active``.
        """
        return sum(1 for c, m in zip(self.text, self.meta, strict=True) if c == char and m.lang == self.active)

    def sub(
        self,
        pattern: re.Pattern[str],
        repl: str | Callable[[re.Match[str]], str],
        *,
        one_node: bool = False,
    ) -> None:
        r"""Replace the matches of ``pattern`` in place, keeping the metadata coherent.

        A match is skipped when it is empty, contains a character whose language is not
        ``active`` (this covers sentinels and URL tokens), or, with ``one_node``, spans more
        than one owner. For an applied match the common prefix and suffix of match and
        replacement keep their metadata. New characters take the owner of the first replaced
        character, or, for a pure insertion, of the first kept suffix character (else the last
        kept prefix character), and ``lang = active``. ``\x02``/``\x03`` in the replacement
        mark ``sup`` text and are removed.

        Args:
            pattern: The compiled pattern.
            repl: A replacement template or a function of the match.
            one_node: Skip matches whose characters come from several text nodes.
        """
        out_text: list[str] = []
        out_meta: list[Meta] = []
        pos = 0
        for m in pattern.finditer(self.text):
            start, end = m.span()
            if start == end:
                continue
            span = self.meta[start:end]
            if any(x.lang != self.active for x in span):
                continue
            if one_node and len({x.owner for x in span}) > 1:
                continue
            replacement = m.expand(repl) if isinstance(repl, str) else repl(m)
            old = self.text[start:end]
            if replacement == old:
                continue
            new = _decode(replacement)
            limit = min(len(old), len(new))
            p = 0
            while p < limit and new[p] == (old[p], span[p].sup):
                p += 1
            s = 0
            while s < limit - p and new[len(new) - 1 - s] == (old[len(old) - 1 - s], span[len(old) - 1 - s].sup):
                s += 1
            middle = new[p : len(new) - s]
            if len(old) - p - s > 0:
                owner = span[p].owner
            elif s:
                owner = span[len(old) - s].owner
            else:
                owner = span[p - 1].owner
            out_text.append(self.text[pos:start])
            out_meta.extend(self.meta[pos:start])
            out_text.append(old[:p] + "".join(c for c, _ in middle) + old[len(old) - s :])
            out_meta.extend(span[:p])
            out_meta.extend(Meta(owner, self.active, sup) for _, sup in middle)
            out_meta.extend(span[len(old) - s :])
            pos = end
        out_text.append(self.text[pos:])
        out_meta.extend(self.meta[pos:])
        self.text = "".join(out_text)
        self.meta = out_meta
