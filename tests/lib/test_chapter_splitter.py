# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.chapter_splitter and the packaged chapter template."""

from __future__ import annotations

from importlib import resources
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from clet.errors import SplitFileError
from clet.lib.chapter_splitter import (
    SPLIT_MARKER,
    detect_language,
    plan_chapters,
    plan_named_chapters,
    read_utf8,
    render_chapter,
    split_at_ids,
    split_into_chapters,
    to_roman,
)
from clet.lib.xml_io import XHTML_NS, parse_xml

if TYPE_CHECKING:
    from pathlib import Path

XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
EPUB_TYPE = "{http://www.idpf.org/2007/ops}type"


def test_packaged_chapter_template_placeholders() -> None:
    """The packaged template carries the language, id and text placeholders in place."""
    data = (resources.files("clet") / "data" / "templates" / "chapter.xhtml").read_bytes()
    root = parse_xml(data)

    assert root.get(XML_LANG) == "{{LANGUAGE}}"
    assert root.get("lang") == "{{LANGUAGE}}"

    body = root.find(f"{{{XHTML_NS}}}body")
    assert body is not None
    assert body.get(EPUB_TYPE) == "bodymatter chapter"

    section = body.find(f"{{{XHTML_NS}}}section")
    assert section is not None
    assert section.get("id") == "{{ID}}"

    assert data.decode("utf-8").count("{{TEXT}}") == 1
    assert (section.text or "").strip() == "{{TEXT}}"
    assert len(section) == 0


_LINE = st.text(alphabet="ab é\u0153\u00ab\u00bb\u00a0\t\r-", min_size=0, max_size=20)
_WORD = st.text(alphabet="abé\u0153\u00ab-", min_size=1, max_size=5)


@st.composite
def _segment(draw: st.DrawFn) -> str:
    """Draw a segment whose first and last lines hold a non-blank character.

    Otherwise a marker next to it would be "alone on its line", and the design drops that line break.
    """
    first = draw(_LINE) + draw(_WORD) + draw(_LINE)
    if not draw(st.booleans()):
        return first
    middle = draw(st.lists(_LINE, max_size=3))
    last = draw(_LINE) + draw(_WORD) + draw(_LINE)
    return "\n".join([first, *middle, last])


# Feature: split-file-command, Property 1: Segment round trip
# **Validates: Requirements 4.1, 4.2, 4.3, 4.9, 8.2, 8.6**
@settings(max_examples=100)
@given(segments=st.lists(_segment(), min_size=1, max_size=50))
def test_segment_round_trip(segments: list[str]) -> None:
    """Joining segments with the marker and splitting returns the same segments."""
    assert split_into_chapters(SPLIT_MARKER.join(segments)) == segments


M = SPLIT_MARKER


def test_read_utf8_strips_one_bom_and_keeps_a_second(tmp_path: Path) -> None:
    """Exactly one leading BOM is removed."""
    path = tmp_path / "a.html"
    path.write_bytes("\ufeff\ufeffcafé".encode())

    assert read_utf8(path) == "\ufeffcafé"


def test_read_utf8_plain_text(tmp_path: Path) -> None:
    """Text without BOM is returned unchanged, CRLF included."""
    path = tmp_path / "a.html"
    path.write_bytes(b"a\r\nb")

    assert read_utf8(path) == "a\r\nb"


def test_read_utf8_missing_file(tmp_path: Path) -> None:
    """A missing file raises an error naming the file."""
    path = tmp_path / "missing.html"
    with pytest.raises(SplitFileError, match=r"missing\.html"):
        read_utf8(path)


def test_read_utf8_directory(tmp_path: Path) -> None:
    """A directory is not a regular file."""
    with pytest.raises(SplitFileError, match=tmp_path.name):
        read_utf8(tmp_path)


def test_read_utf8_invalid_utf8(tmp_path: Path) -> None:
    """Invalid UTF-8 raises an error naming the file."""
    path = tmp_path / "bad.html"
    path.write_bytes(b"caf\xe9")
    with pytest.raises(SplitFileError, match=r"bad\.html"):
        read_utf8(path)


def test_split_leading_and_trailing_markers() -> None:
    """Leading and trailing markers produce no empty chapter."""
    assert split_into_chapters(f"{M}\nA\n{M}\nB\n{M}\n") == ["A\n", "B\n"]
    assert split_into_chapters(f"  {M}A{M}  ") == ["A"]


def test_split_consecutive_markers_names_line() -> None:
    """Nothing between two markers is an error naming the line of the second marker."""
    with pytest.raises(SplitFileError, match=r"line 4\b"):
        split_into_chapters(f"A\n{M}\n\n{M}\nB")
    with pytest.raises(SplitFileError, match=r"line 1\b"):
        split_into_chapters(f"A{M}{M}B")


def test_split_several_markers_on_one_line_keep_text() -> None:
    """Markers sharing a line with text keep that text and the line break."""
    assert split_into_chapters(f"a{M}b{M}c\nd") == ["a", "b", "c\nd"]


def test_split_lone_marker_line_drops_its_break() -> None:
    """A marker alone on its line takes its LF or CRLF with it."""
    assert split_into_chapters(f"A\n{M}\nB") == ["A\n", "B"]
    assert split_into_chapters(f"A\r\n{M}\r\nB") == ["A\r\n", "B"]
    assert split_into_chapters(f"A{M}\nB") == ["A", "\nB"]  # not alone on its line: break kept


def test_split_without_marker_returns_whole_text() -> None:
    """A text without marker is one segment, verbatim."""
    assert split_into_chapters("  a\r\nb\n") == ["  a\r\nb\n"]


@pytest.mark.parametrize("text", ["", " \n\t\r\n", f"{M}", f" {M}\n{M} "])
def test_split_whitespace_only_input(text: str) -> None:
    """Whitespace-only input, with or without markers, is an error."""
    with pytest.raises(SplitFileError):
        split_into_chapters(text)


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ('<html xml:lang="fr" lang="en"><body/></html>', "fr"),
        ('<html lang="en" xml:lang="fr"><body/></html>', "fr"),
        ('<html xml:lang="fr-CA"><body/></html>', "fr-CA"),
        ('<html lang="en-GB"><body/></html>', "en-GB"),
        ('<html xml:lang="not a tag!" lang="en"><body/></html>', "en"),
        ('<html xml:lang="" lang="en"><body/></html>', "en"),
        ('<html xml:lang="" lang=""><body/></html>', None),
        ('<html lang="!!"><body/></html>', None),
        ('<html xml:lang="??" lang="--"><body/></html>', None),
        ("<html><body/></html>", None),
        ("<p>Bonjour</p>", None),
        ("", None),
    ],
)
def test_detect_language(html: str, expected: str | None) -> None:
    """The root xml:lang wins over lang; malformed or empty values fall through."""
    assert detect_language(html) == expected


_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def _parse_roman(numeral: str) -> int:
    """Reference parser: subtract a symbol that precedes a larger one, add it otherwise."""
    values = [_ROMAN_VALUES[c] for c in numeral]
    return sum(-v if i + 1 < len(values) and v < values[i + 1] else v for i, v in enumerate(values))


# Feature: split-file-command, Property 5: Roman numeral round trip
# Exhaustive over the whole 1..3999 domain, which is cheaper than sampling it.
def test_roman_numeral_round_trip() -> None:
    """Parsing ``to_roman(n)`` gives back ``n`` for every n in 1..3999.

    **Validates: Requirements 5.5, 8.3, 8.6**
    """
    for n in range(1, 4000):
        assert _parse_roman(to_roman(n)) == n


_FORMAT_PART = st.text(alphabet="abc-_.é %", max_size=6).filter(lambda s: "%n" not in s)


@st.composite
def _numbering(draw: st.DrawFn) -> tuple[int, int, str]:
    """Draw ``(start, count, format)`` with the whole run inside 1..3999 and ``%n`` in the format."""
    start = draw(st.integers(min_value=1, max_value=3999))
    count = draw(st.integers(min_value=1, max_value=min(50, 3999 - start + 1)))
    parts = draw(st.lists(_FORMAT_PART, min_size=2, max_size=4))
    return start, count, "%n".join(parts)


# Feature: split-file-command, Property 3: Numbering and filename formatting
# **Validates: Requirements 5.1, 5.2, 8.6**
@settings(max_examples=100)
@given(params=_numbering())
def test_numbering_and_filename_formatting(params: tuple[int, int, str]) -> None:
    """Numbers form the arithmetic run from ``start``; filenames replace every ``%n``."""
    start, count, filename_format = params
    chapters = plan_chapters([f"text {i}" for i in range(count)], start, filename_format)

    assert [c.number for c in chapters] == list(range(start, start + count))
    for chapter in chapters:
        assert chapter.filename == filename_format.replace("%n", str(chapter.number))


_TEMPLATE = (resources.files("clet") / "data" / "templates" / "chapter.xhtml").read_text(encoding="utf-8")

_TEXT_ALPHABET = st.text(alphabet="ab é\u0153\u00ab\u00bb\n\r\t<>/&\"'", max_size=20)
_PLACEHOLDER = st.sampled_from(
    ["{{ID}}", "{{TEXT}}", "{{LANGUAGE}}", "{{NUMBER}}", "{{NUMERAL}}", "{{FOO}}", "{{", "}}", "{{TEXT"]
)
_CHAPTER_TEXT = st.lists(st.one_of(_TEXT_ALPHABET, _PLACEHOLDER), max_size=8).map("".join)


# Feature: split-file-command, Property 4: Single-pass rendering preserves chapter text
# **Validates: Requirements 5.3, 5.7, 5.8, 8.4, 8.6**
@settings(max_examples=100)
@given(text=_CHAPTER_TEXT, number=st.integers(min_value=1, max_value=3999))
def test_render_preserves_chapter_text(text: str, number: int) -> None:
    """The chapter text appears unchanged in the output, even if it holds placeholders."""
    (chapter,) = plan_chapters([text], number, "chapter-%n.xhtml")

    assert text in render_chapter(_TEMPLATE, chapter, "fr")


_SUBTAG = st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=1, max_size=8)
_LANGUAGE_TAG = st.lists(_SUBTAG, min_size=1, max_size=4).map("-".join)


# Feature: split-file-command, Property 2: Language used verbatim in every chapter
# **Validates: Requirements 3.1, 8.6**
@settings(max_examples=100)
@given(tag=_LANGUAGE_TAG, segments=st.lists(_CHAPTER_TEXT, min_size=1, max_size=5))
def test_language_used_verbatim_in_every_chapter(tag: str, segments: list[str]) -> None:
    """Each rendered chapter has the tag, byte for byte, as root xml:lang and lang."""
    for chapter in plan_chapters(segments, 1, "chapter-%n.xhtml"):
        rendered = render_chapter(_TEMPLATE, chapter, tag)
        root_tag = rendered.split("<head>", 1)[0]

        assert f'xml:lang="{tag}"'.encode() in root_tag.encode("utf-8")
        assert f' lang="{tag}"'.encode() in root_tag.encode("utf-8")


@pytest.mark.parametrize(
    ("number", "numeral"), [(1, "I"), (4, "IV"), (9, "IX"), (1994, "MCMXCIV"), (3999, "MMMCMXCIX")]
)
def test_to_roman_examples(number: int, numeral: str) -> None:
    """Known numbers give subtractive Roman numerals."""
    assert to_roman(number) == numeral


@pytest.mark.parametrize("number", [0, 4000, -1])
def test_to_roman_out_of_range(number: int) -> None:
    """Numbers outside 1..3999 raise an error naming the number."""
    with pytest.raises(SplitFileError, match=str(number)):
        to_roman(number)


@pytest.mark.parametrize(("start_at", "count"), [(0, 1), (4000, 1), (3999, 2)])
def test_plan_chapters_out_of_range(start_at: int, count: int) -> None:
    """A run leaving 1..3999 raises."""
    with pytest.raises(SplitFileError):
        plan_chapters(["x"] * count, start_at, "c-%n.xhtml")


def test_render_placeholders_land_correctly() -> None:
    """ID, NUMBER, NUMERAL, TEXT and LANGUAGE are replaced; unknown tokens survive."""
    (chapter,) = plan_chapters(["<p>Hi {{ID}}</p>"], 4, "chapter-%n.xhtml")
    template = "{{LANGUAGE}}|{{ID}}|{{NUMBER}}|{{NUMERAL}}|{{TEXT}}|{{FOO}}"

    assert render_chapter(template, chapter, "fr") == "fr|chapter-4|4|IV|<p>Hi {{ID}}</p>|{{FOO}}"


def test_split_at_ids_cuts_at_tags_verbatim() -> None:
    """Each chapter starts at its tag; the text is kept verbatim, quotes of either kind."""
    text = "\n<section id=\"a\">\n<p>1</p>\n</section>\n<section class='x' id='b'>\r\n<p>2</p>\n</section>\n"
    assert split_at_ids(text, ["a", "b"]) == [
        '<section id="a">\n<p>1</p>\n</section>\n',
        "<section class='x' id='b'>\r\n<p>2</p>\n</section>\n",
    ]
    assert "".join(split_at_ids(text, ["a", "b"])) == text.lstrip()


def test_split_at_ids_ignores_prefix_ids() -> None:
    """An id must match exactly, not as a prefix or as another attribute."""
    text = '<p data-id="a">x</p><p id="ab">y</p><p id="a">z</p>'
    assert split_at_ids(text, ["a"]) == ['<p id="a">z</p>']


def test_split_at_ids_missing_id() -> None:
    """An unknown id raises an error naming it."""
    with pytest.raises(SplitFileError, match="nope"):
        split_at_ids('<p id="a">x</p>', ["a", "nope"])


def test_split_at_ids_out_of_order() -> None:
    """An id that only occurs before the previous one is not found."""
    with pytest.raises(SplitFileError, match="'a'"):
        split_at_ids('<p id="a">x</p><p id="b">y</p>', ["b", "a"])


def test_split_at_ids_text_before_first(caplog: pytest.LogCaptureFixture) -> None:
    """Text before the first id is dropped with a warning."""
    assert split_at_ids('intro<p id="a">x</p>', ["a"]) == ['<p id="a">x</p>']
    assert "'a'" in caplog.text


def test_plan_named_chapters() -> None:
    """Filenames are used as given; the id drops ``.xhtml``; numbering starts at ``start_at``."""
    chapters = plan_named_chapters(["x", "y"], 3, ["intro.xhtml", "ch"])
    assert [(c.number, c.chapter_id, c.filename, c.text) for c in chapters] == [
        (3, "intro", "intro.xhtml", "x"),
        (4, "ch", "ch", "y"),
    ]


def test_plan_named_chapters_out_of_range() -> None:
    """A run leaving 1..3999 raises."""
    with pytest.raises(SplitFileError):
        plan_named_chapters(["x"], 4000, ["a.xhtml"])
