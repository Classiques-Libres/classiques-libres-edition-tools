# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property tests for clet.lib.opf_project."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, cast

from hypothesis import given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.lib import batch
from clet.lib.batch import Output, replace_or_restore
from clet.lib.files import replace_file
from clet.lib.markup_writer import format_tree
from clet.lib.opf_project import natural_key, plan_output

_ALPHABET = "abcZ_-.é0123456789"
_strings = st.text(alphabet=_ALPHABET, max_size=12)


def _model(value: str) -> tuple[tuple[int | str, ...], str]:
    """Return the runs of ``value`` (text first, possibly empty) with the string as tie-break."""
    runs: list[int | str] = [""] if value[:1].isdigit() else []
    runs.extend(int(r) if r.isdigit() else r for r in re.findall(r"\d+|\D+", value))
    return tuple(runs), value


def _precedes(a: str, b: str) -> bool:
    """Compare digit runs as integers and other runs by code point, left to right."""
    runs_a, runs_b = _model(a)[0], _model(b)[0]
    for x, y in zip(runs_a, runs_b, strict=False):
        if x != y:
            # Runs alternate text/int, so both have the same type at the same position.
            return bool(cast("Any", x) < cast("Any", y))
    if len(runs_a) != len(runs_b):
        return len(runs_a) < len(runs_b)
    return a < b


# Feature: build-commands, Property 1: Natural_Order
# **Validates: Requirements 6.12, 8.4, 9.2**
@settings(max_examples=100)
@given(a=_strings, b=_strings)
def test_natural_key_compares_runs_left_to_right(a: str, b: str) -> None:
    """``natural_key`` orders two strings as the run-by-run comparison."""
    assert (natural_key(a) < natural_key(b)) == _precedes(a, b)


# Feature: build-commands, Property 1: Natural_Order
@settings(max_examples=100)
@given(items=st.lists(_strings, unique=True, max_size=12), data=st.data())
def test_natural_sort_ignores_input_order(items: list[str], data: st.DataObject) -> None:
    """Sorting any permutation of the same strings gives the same result."""
    shuffled = data.draw(st.permutations(items))
    assert sorted(shuffled, key=natural_key) == sorted(items, key=natural_key)


# Feature: build-commands, Property 1: Natural_Order
@settings(max_examples=100)
@given(prefix=st.text(alphabet="abc_-", max_size=5), low=st.integers(0, 999), gap=st.integers(1, 999))
def test_smaller_number_precedes_larger(prefix: str, low: int, gap: int) -> None:
    """``ch2`` precedes ``ch10``: digit runs compare as integers."""
    assert natural_key(f"{prefix}{low}") < natural_key(f"{prefix}{low + gap}")


# Feature: build-commands, Property 17: All-or-nothing writes
# **Validates: Requirements 3.5, 3.7, 3.8, 3.9**
@settings(max_examples=100, deadline=None)
@given(
    contents=st.lists(st.tuples(st.binary(max_size=8), st.binary(max_size=8)), min_size=1, max_size=6),
    data=st.data(),
)
def test_replace_or_restore_is_all_or_nothing(contents: list[tuple[bytes, bytes]], data: st.DataObject) -> None:
    """A failed write restores every file; without failure every file has its new content."""
    fail_at = data.draw(st.integers(0, len(contents)))  # len(contents) means no failure
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        outputs: list[Output] = []
        for index, (old, new) in enumerate(contents):
            path = Path(tmp) / f"f{index}.txt"
            path.write_bytes(old)
            outputs.append(Output(path, new, old))
        calls = 0
        failed = False

        def flaky(path: Path, content: bytes) -> None:
            nonlocal calls, failed
            if not failed:
                calls += 1
                if calls - 1 == fail_at:
                    failed = True
                    message = f"cannot write {path}"
                    raise batch.CletError(message)
            replace_file(path, content)

        original = batch.replace_file
        batch.replace_file = flaky
        try:
            if fail_at < len(contents):
                try:
                    replace_or_restore(outputs)
                except batch.BuildError:
                    pass
                else:
                    raise AssertionError("BuildError expected")
                expected = [old for old, _new in contents]
            else:
                assert replace_or_restore(outputs) == [o.path for o in outputs]
                expected = [new for _old, new in contents]
        finally:
            batch.replace_file = original
        assert [o.path.read_bytes() for o in outputs] == expected


# Feature: build-commands, Property 17: All-or-nothing writes
@settings(max_examples=100)
@given(name=st.text(alphabet="abc", min_size=1, max_size=5), changed=st.booleans())
def test_plan_output_plans_nothing_for_equal_bytes(name: str, changed: bool) -> None:
    """``plan_output`` returns ``None`` exactly when the formatted tree equals the old bytes."""
    path = Path("x.xml")
    tree = etree.ElementTree(etree.Element(name))
    formatted = format_tree(tree, path=path).encode("utf-8")
    old = formatted + b" " if changed else formatted
    planned = plan_output(path, tree, old)
    assert (planned is None) == (not changed)
    if planned is not None:
        assert planned.data == formatted
        assert planned.old == old
