# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property and example tests for ``clet.lib.interactive_replacer``."""

from __future__ import annotations

import io
import re
from typing import TYPE_CHECKING

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from clet.errors import InteractiveReplaceError
from clet.lib.interactive_replacer import (
    ANSI,
    TEXT,
    apply_decisions,
    compile_pattern,
    decide,
    markers_for,
    read_answer,
    read_file,
    render_match,
    write_file,
    write_out,
)

if TYPE_CHECKING:
    from pathlib import Path

    from hypothesis.strategies import DrawFn, SearchStrategy

_ALPHABET = "abAB \n\r\u00a0\u202fé-"
_TEXTS = st.text(alphabet=_ALPHABET, max_size=60)
_LITERALS = st.sampled_from(["a", "b", "A", "é", "\n", "\u00a0", "-", " "]).map(re.escape)
_CLASSES = st.sampled_from(["[ab]", "[^a]", r"\s", r"\w", "."])
_QUANTIFIERS = st.sampled_from(["", "", "*", "+", "?", "*?", "{0,2}"])


def _combine(bits: list[re.RegexFlag]) -> re.RegexFlag:
    """Or the given flags together.

    Args:
        bits: The flags.

    Returns:
        Their union (no flag for an empty list).
    """
    flags = re.RegexFlag(0)
    for bit in bits:
        flags |= bit
    return flags


_FLAGS: SearchStrategy[re.RegexFlag] = st.lists(
    st.sampled_from([re.IGNORECASE, re.MULTILINE, re.DOTALL]), unique=True
).map(lambda bits: _combine(bits))


@st.composite
def _fragment(draw: DrawFn, groups: list[str]) -> str:
    """Draw one valid regex fragment, recording the capture groups it defines.

    Args:
        draw: The Hypothesis draw function.
        groups: Receives the name or number (as text) reference of each new group, in order.

    Returns:
        The regex fragment.
    """
    atom = draw(st.one_of(_LITERALS, _CLASSES))
    kind = draw(st.sampled_from(["plain", "numbered", "named", "optional", "alt", "anchor", "lookbehind"]))
    if kind == "numbered":
        groups.append(str(len(groups) + 1))
        return f"({atom}){draw(_QUANTIFIERS)}"
    if kind == "named":
        name = f"g{len(groups) + 1}"
        groups.append(name)
        return f"(?P<{name}>{atom}){draw(_QUANTIFIERS)}"
    if kind == "optional":
        groups.append(str(len(groups) + 1))
        return f"({atom})?"
    if kind == "alt":
        return f"(?:{atom}|{draw(_LITERALS)}){draw(_QUANTIFIERS)}"
    if kind == "anchor":
        return draw(st.sampled_from(["^", "$"]))
    if kind == "lookbehind":
        return f"(?<={draw(_LITERALS)})"
    return atom + draw(_QUANTIFIERS)


@st.composite
def _pattern_and_template(draw: DrawFn) -> tuple[str, str, re.RegexFlag]:
    """Draw a valid ``(regex, template, flags)`` triple.

    Args:
        draw: The Hypothesis draw function.

    Returns:
        A regex, a replacement template valid for it, and flags.
    """
    groups: list[str] = []
    regex = "".join(draw(st.lists(_fragment(groups), min_size=1, max_size=4)))
    refs: list[SearchStrategy[str]] = [st.sampled_from(["x", "é", "\u00a0", "\n", ""]), st.just(r"\g<0>")]
    for i, ref in enumerate(groups, start=1):
        refs.append(st.just(f"\\{i}"))
        if not ref.isdigit():
            refs.append(st.just(f"\\g<{ref}>"))
    template = "".join(draw(st.lists(st.one_of(refs), max_size=4)))
    return regex, template, draw(_FLAGS)


# Feature: interactive-replace-command, Property 1: Accept all equals re.sub
@settings(max_examples=100)
@given(case=_pattern_and_template(), text=_TEXTS)
def test_accept_all_equals_re_sub(case: tuple[str, str, re.RegexFlag], text: str) -> None:
    """Accepting every match gives the same text as ``Pattern.sub``.

    **Validates: Requirements 6.2, 3.3, 3.5, 3.6**
    """
    regex, template, flags = case
    pattern = compile_pattern(regex, template, flags)
    matches = list(pattern.finditer(text))
    expansions = [m.expand(template) for m in matches]
    result = apply_decisions(text, matches, expansions, [True] * len(matches))
    assert result == pattern.sub(template, text)


# Feature: interactive-replace-command, Property 2: Reject all is the identity
@settings(max_examples=100)
@given(case=_pattern_and_template(), text=_TEXTS)
def test_reject_all_is_identity(case: tuple[str, str, re.RegexFlag], text: str) -> None:
    """Rejecting every match leaves the text unchanged.

    **Validates: Requirements 6.3**
    """
    regex, template, flags = case
    pattern = compile_pattern(regex, template, flags)
    matches = list(pattern.finditer(text))
    expansions = [m.expand(template) for m in matches]
    assert apply_decisions(text, matches, expansions, [False] * len(matches)) == text


# Feature: interactive-replace-command, Property 3: Only accepted Matches change
@settings(max_examples=100)
@given(case=_pattern_and_template(), text=_TEXTS, data=st.data())
def test_only_accepted_matches_change(case: tuple[str, str, re.RegexFlag], text: str, data: st.DataObject) -> None:
    """Only accepted matches are replaced; the gaps between them stay unchanged and in order.

    **Validates: Requirements 6.4, 6.1**
    """
    regex, template, flags = case
    pattern = compile_pattern(regex, template, flags)
    matches = list(pattern.finditer(text))
    expansions = [m.expand(template) for m in matches]
    decisions = data.draw(st.lists(st.booleans(), min_size=len(matches), max_size=len(matches)))
    expected = text
    for match, expansion, accepted in reversed(list(zip(matches, expansions, decisions, strict=True))):
        if accepted:
            expected = expected[: match.start()] + expansion + expected[match.end() :]
    assert apply_decisions(text, matches, expansions, decisions) == expected


# Feature: interactive-replace-command, Property 4: Settle-the-rest answers equal per-match answers
@settings(max_examples=100)
@given(case=_pattern_and_template(), text=_TEXTS, data=st.data(), final=st.sampled_from(["a", "r", "q"]))
def test_settle_the_rest_equals_per_match_answers(
    case: tuple[str, str, re.RegexFlag], text: str, data: st.DataObject, final: str
) -> None:
    """``a``, ``r`` and ``q`` give the same decisions and text as the expanded ``y``/``n`` answers.

    **Validates: Requirements 6.5, 5.3, 5.4, 5.5**
    """
    regex, template, flags = case
    pattern = compile_pattern(regex, template, flags)
    matches = list(pattern.finditer(text))
    total = len(matches)
    assume(total >= 1)
    k = data.draw(st.integers(min_value=0, max_value=total - 1))
    prefix = data.draw(st.lists(st.sampled_from(["y", "n"]), min_size=k, max_size=k))

    calls: list[int] = []
    script = iter([*prefix, final])

    def ask(index: int) -> str:
        calls.append(index)
        return next(script)

    accepted, _stop = decide(total, ask)
    rest = "y" if final == "a" else "n"
    expanded = [*prefix, *[rest] * (total - k)]
    expected = [answer == "y" for answer in expanded]

    assert len(calls) == k + 1
    assert accepted == expected
    expansions = [m.expand(template) for m in matches]
    assert apply_decisions(text, matches, expansions, accepted) == apply_decisions(text, matches, expansions, expected)


# ---- Example tests ----


def test_compile_pattern_bad_regex_reports_reason_and_position() -> None:
    """An invalid regex gives a message with the reason and the position."""
    with pytest.raises(InteractiveReplaceError) as info:
        compile_pattern("a(", "x", re.RegexFlag(0))
    message = str(info.value)
    assert "missing )" in message
    assert "position 1" in message


@pytest.mark.parametrize(("regex", "template"), [("(a)", r"\9"), ("(a)", r"\q"), ("(a)", r"\g<x>")])
def test_compile_pattern_rejects_bad_templates(regex: str, template: str) -> None:
    """Unknown group references and bad escapes in the template are rejected."""
    with pytest.raises(InteractiveReplaceError, match="invalid replacement"):
        compile_pattern(regex, template, re.RegexFlag(0))


@pytest.mark.parametrize("template", [r"\1", r"\g<1>"])
def test_compile_pattern_accepts_group_references(template: str) -> None:
    """Numbered group references are accepted."""
    assert compile_pattern("(a)", template, re.RegexFlag(0)).pattern == "(a)"


def _render(regex: str, text: str, expansion: str) -> str:
    """Render the first match of ``regex`` in ``text`` with text markers.

    Args:
        regex: The regular expression.
        text: The text searched.
        expansion: The replacement shown.

    Returns:
        The rendered display.
    """
    match = re.search(regex, text)
    assert match
    return render_match(text, match, expansion, index=1, total=2, markers=TEXT)


def test_render_single_line() -> None:
    """A single-line match shows the location, then the original and replacement lines."""
    assert _render("cd", "ab cd ef", "XY") == ("line 1, match 1 of 2\n-    1 | ab [[cd]] ef\n+    1 | ab [[XY]] ef\n")


def test_render_match_over_two_lines() -> None:
    """A match over two lines numbers each line of the original."""
    out = _render("b\nc", "x\nab\ncd\ny", "X")
    assert out == "line 2, match 1 of 2\n-    2 | a[[b\n-    3 | c]]d\n+    2 | a[[X]]d\n"


def test_render_empty_match() -> None:
    """An empty match shows the markers side by side."""
    assert _render("(?=b)", "ab", "X") == "line 1, match 1 of 2\n-    1 | a[[]]b\n+    1 | a[[X]]b\n"


def test_render_truncates_context() -> None:
    """Only 60 characters are kept on each side, with an ellipsis."""
    out = _render("M", "x" * 100 + "M" + "y" * 100, "N")
    assert f"-    1 | …{'x' * 60}[[M]]{'y' * 60}…\n" in out


def test_render_expansion_with_newline() -> None:
    """An expansion holding a newline is shown over two numbered lines."""
    out = _render("M", "aMb", "1\n2")
    assert out.endswith("+    1 | a[[1\n+    2 | 2]]b\n")


def test_render_visible_spaces_and_no_crlf() -> None:
    """NBSP, NNBSP and TAB get visible glyphs; the CR of a CRLF is not shown."""
    out = _render("M", "a\u00a0M\u202f\tb\r\nnext", "N")
    assert "-    1 | a⍽[[M]]⎵→b\n" in out
    assert "\r" not in out


class _Tty(io.StringIO):
    """A string stream that claims to be a terminal."""

    def isatty(self) -> bool:
        """Report a terminal.

        Returns:
            Always ``True``.
        """
        return True


def test_markers_ansi_on_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """A terminal without NO_COLOR gets ANSI markers."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert markers_for(_Tty()) == ANSI


def test_markers_text_without_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-terminal gets text markers, and so does a terminal with NO_COLOR."""
    monkeypatch.setenv("NO_COLOR", "1")
    assert markers_for(io.StringIO()) == TEXT
    assert markers_for(_Tty()) == TEXT


def test_write_out_escapes_unencodable() -> None:
    """Characters the stream cannot encode are written as escapes."""
    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding="ascii")
    write_out(stream, "a\u2009b")
    assert buffer.getvalue() == b"a\\u2009b"


def test_read_answer_retries_after_invalid() -> None:
    """An invalid answer is reported and the prompt shown again."""
    out = io.StringIO()
    assert read_answer(io.StringIO("x\ny\n"), out) == "y"
    assert "please answer" in out.getvalue()
    assert out.getvalue().count("[q] save and quit?") == 2


def test_read_answer_uppercase() -> None:
    """An uppercase answer is accepted."""
    assert read_answer(io.StringIO("A\n"), io.StringIO()) == "a"


def test_read_answer_empty_line_is_invalid() -> None:
    """An empty line is an invalid answer."""
    out = io.StringIO()
    assert read_answer(io.StringIO("\nn\n"), out) == "n"
    assert "please answer" in out.getvalue()


def test_read_answer_end_of_input_is_quit() -> None:
    """End of input counts as ``q``."""
    assert read_answer(io.StringIO(""), io.StringIO()) == "q"


def test_bom_is_kept(tmp_path: Path) -> None:
    """A file with a BOM is read without it and written back with it."""
    path = tmp_path / "a.xhtml"
    path.write_bytes(b"\xef\xbb\xbfcaf\xc3\xa9")
    text, bom = read_file(path)
    assert (text, bom) == ("café", True)
    write_file(path, text + "!", bom=bom)
    assert path.read_bytes() == b"\xef\xbb\xbfcaf\xc3\xa9!"


def test_invalid_utf8_message_has_offset(tmp_path: Path) -> None:
    """Invalid UTF-8 is reported with the offset of the bad byte."""
    path = tmp_path / "a.xhtml"
    path.write_bytes(b"ab\xff")
    with pytest.raises(InteractiveReplaceError, match="offset 2"):
        read_file(path)
