# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.typography.tracked (placement, skipping, sup markers)."""

from __future__ import annotations

import re

from clet.lib.typography.tracked import SUP_END, SUP_START, TrackedText


def _tracked(*parts: tuple[str, int, str | None]) -> TrackedText:
    """Build a TrackedText from parts with ``fr`` active."""
    tracked = TrackedText.from_parts(list(parts))
    tracked.active = "fr"
    return tracked


def _owners(tracked: TrackedText) -> list[int]:
    """Return the owner of each character."""
    return [m.owner for m in tracked.meta]


def test_replacement_goes_to_first_replaced_character_owner() -> None:
    """A replaced span (here across two owners) is owned by its first character."""
    tracked = _tracked(("a ", 0, "fr"), ("b", 1, "fr"))
    tracked.sub(re.compile(r" b"), "XY")
    assert tracked.text == "aXY"
    assert _owners(tracked) == [0, 0, 0]


def test_pure_insertion_goes_to_first_kept_suffix_owner() -> None:
    """An inserted space joins the owner of the punctuation that follows."""
    tracked = _tracked(("texte", 0, "fr"), (":", 1, "fr"))
    tracked.sub(re.compile(r"e:"), "e\u00a0:")
    assert tracked.text == "texte\u00a0:"
    assert _owners(tracked) == [0, 0, 0, 0, 0, 1, 1]


def test_pure_insertion_without_suffix_uses_last_prefix_owner() -> None:
    """With no kept suffix, an insertion takes the owner of the last kept character."""
    tracked = _tracked(("a", 0, "fr"))
    tracked.sub(re.compile(r"a"), "ab")
    assert _owners(tracked) == [0, 0]


def test_match_across_sentinel_is_skipped() -> None:
    """Sentinels have lang None, so a match covering one is left alone."""
    tracked = _tracked(("a ", 0, "fr"), ("\x00", -1, None), ("b", 1, "fr"))
    tracked.sub(re.compile(r"a \x00b"), "X")
    assert tracked.text == "a \x00b"


def test_match_across_url_token_is_skipped() -> None:
    """URL tokens lose their language, so rules do not touch them."""
    tracked = _tracked(("voir http://a.b/c;d ok;", 0, "fr"))
    tracked.sub(re.compile(r";"), "\u202f;")
    assert tracked.text == "voir http://a.b/c;d ok\u202f;"


def test_match_across_other_language_is_skipped() -> None:
    """Characters of another language are never rewritten."""
    tracked = _tracked(("a ", 0, "fr"), ("b ;", 1, "en"))
    tracked.sub(re.compile(r" ;"), "\u202f;")
    assert tracked.text == "a b ;"


def test_one_node_skips_multi_owner_matches() -> None:
    """``one_node`` skips a match spanning two owners but keeps single-owner ones."""
    tracked = _tracked(("a", 0, "fr"), ("b", 1, "fr"), ("cc", 2, "fr"))
    tracked.sub(re.compile(r"ab|cc"), "-", one_node=True)
    assert tracked.text == "ab-"
    assert _owners(tracked) == [0, 1, 2]


def test_sup_markers_set_flag_and_are_stripped() -> None:
    """Characters between the markers get ``sup=True``; the markers disappear."""
    tracked = _tracked(("1er", 0, "fr"))
    tracked.sub(re.compile(r"(?<=1)er"), f"{SUP_START}er{SUP_END}")
    assert tracked.text == "1er"
    assert [m.sup for m in tracked.meta] == [False, True, True]


def test_owner_order_stays_non_decreasing() -> None:
    """After several edits the owners of real characters never go backwards."""
    tracked = _tracked(("a ;", 0, "fr"), (" b !", 1, "fr"), (" c ?", 2, "fr"))
    tracked.sub(re.compile(r" ([;!?])"), "\u202f\\1")
    tracked.sub(re.compile(r"\u202f?(?= b)"), "\u00a0")
    owners = _owners(tracked)
    assert owners == sorted(owners)
    assert len(owners) == len(tracked.text)


def test_from_string_sets_active_and_language() -> None:
    """``from_string`` builds a one-owner text whose ``active`` is its language."""
    tracked = TrackedText.from_string("ab", "en")
    assert tracked.active == "en"
    assert [(m.owner, m.lang) for m in tracked.meta] == [(0, "en"), (0, "en")]
