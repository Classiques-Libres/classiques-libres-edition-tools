# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for ``clet.lib.css_formatter``."""

# pyright: reportPrivateUsage=false

from __future__ import annotations

import re
from itertools import pairwise

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from clet.errors import CleanError
from clet.lib.css_formatter import (
    _IMPORTANT,
    Comment,
    Item,
    Rule,
    Statement,
    _collapse,
    _top_level,
    format_css,
    parse_css,
)

_ws = st.text(alphabet=" \t\r\n", max_size=3)
_req_ws = st.text(alphabet=" \t\r\n", min_size=1, max_size=3)

_comment = st.text(alphabet="abc \n*/-", max_size=8).map(lambda s: "/*" + s.replace("*/", "* /") + "*/")

_selector = st.sampled_from(
    [
        "a",
        "DIV.Cls",
        "p > em",
        ":is(a, b)",
        "a:not(.x, .y)",
        '[x="a,b"]',
        "[data-x='1,2']",
        "ul li::before",
        'a[title="{;}"]',
    ]
)


@st.composite
def _selector_list(draw: st.DrawFn) -> str:
    """Draw a selector list with random whitespace around the commas."""
    selectors = draw(st.lists(_selector, min_size=1, max_size=3))
    seps = [draw(_ws) + "," + draw(_ws) for _ in selectors[1:]]
    return selectors[0] + "".join(s + sel for s, sel in zip(seps, selectors[1:], strict=True))


_name = st.sampled_from(["color", "Margin-Top", "BACKGROUND", "--Custom", "--x-Y", "font-family"])
_value = st.sampled_from(
    [
        "Red",
        "1px  solid\tblack",
        '"a;b{c}  d"',
        "'x:y'",
        "url(a b.png)",
        "url( 'x  y.png' )",
        'url("z.png")',
        "var(--x, 1px)",
        "calc(1px +  2px)",
        "a\\;b",
    ]
)


@st.composite
def _declaration(draw: st.DrawFn) -> str:
    """Draw a declaration, possibly ``!important``, with random whitespace."""
    important = draw(st.sampled_from(["", "!important", "!  IMPORTANT", " ! Important"]))
    return draw(_name) + draw(_ws) + ":" + draw(_ws) + draw(_value) + draw(_ws) + important


@st.composite
def _body(draw: st.DrawFn) -> str:
    """Draw the inside of a block: declarations and comments."""
    parts = draw(st.lists(st.one_of(_declaration().map(lambda d: d + ";"), _comment), max_size=4))
    return "".join(draw(_ws) + p for p in parts) + draw(_ws)


@st.composite
def _rule(draw: st.DrawFn) -> str:
    """Draw a style rule."""
    return draw(_selector_list()) + draw(_ws) + "{" + draw(_body()) + "}"


@st.composite
def _media(draw: st.DrawFn) -> str:
    """Draw an ``@media`` block with nested rules, possibly nested again."""
    inner = draw(st.lists(_rule(), max_size=2))
    if draw(st.booleans()):
        nested = "@media  (min-width: 1px)" + draw(_ws) + "{" + "".join(inner) + "}"
        inner = [nested]
    return "@media  screen" + draw(_ws) + "{" + draw(_ws) + "".join(draw(_ws) + r for r in inner) + draw(_ws) + "}"


@st.composite
def _stylesheet(draw: st.DrawFn) -> str:
    """Draw a whole stylesheet."""
    head = draw(st.sampled_from(['@charset "utf-8";', "", '@import url("a.css");', "@import 'b.css' screen;"]))
    items = draw(st.lists(st.one_of(_rule(), _media(), _comment), max_size=5))
    return draw(_ws) + head + "".join(draw(_ws) + i for i in items) + draw(_ws)


# Property: CSS idempotence
# Formatting already formatted CSS changes nothing.
@settings(max_examples=100)
@given(css=_stylesheet())
def test_css_idempotence(css: str) -> None:
    """Formatting formatted CSS changes nothing and never raises."""
    once = format_css(css)
    assert format_css(once) == once


_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _norm_text(text: str) -> str:
    """Collapse whitespace, blank comment text and drop whitespace around top-level commas."""
    text = _collapse(_COMMENT.sub("/**/", text))
    cuts = [-1, *_top_level(text, ","), len(text)]
    return ",".join(text[a + 1 : b].strip() for a, b in pairwise(cuts))


def _norm_statement(text: str) -> str:
    """Normalize a declaration (lower-case name, ``!important``) or an at-rule statement."""
    if text.startswith("@") or not (colons := _top_level(text, ":")):
        return _norm_text(text)
    name = _collapse(text[: colons[0]])
    name = name if name.startswith("--") else name.lower()
    value = _collapse(_COMMENT.sub("/**/", text[colons[0] + 1 :]))
    important = bool(_IMPORTANT.search(value))
    value = _IMPORTANT.sub("", value) if important else value
    return f"{name}:{value.strip()}{'!important' if important else ''}"


def _norm(items: list[Item]) -> list[object]:
    """Reduce parsed items to a comparable form."""
    out: list[object] = []
    for item in items:
        match item:
            case Comment():
                out.append("comment")
            case Statement(text):
                out.append(("statement", _norm_statement(text)))
            case Rule(prelude, children):
                out.append(("rule", _norm_text(prelude), _norm(children)))
    return out


# Property: CSS round trip
# Formatting keeps rules, selectors, declarations and comments in order and ends with one LF.
@settings(max_examples=100)
@given(css=_stylesheet())
def test_css_round_trip(css: str) -> None:
    """Formatting keeps the parsed structure, up to whitespace, name case and comment text."""
    out = format_css(css)
    assert out.endswith("\n")
    assert not out.endswith("\n\n") or out == "\n"
    assert _norm(parse_css(out)) == _norm(parse_css(css))


# Unit tests

_NBSP = "\u00a0"


@pytest.mark.parametrize(
    ("css", "line", "reason"),
    [
        ("a {}\n\n/* open\nstill", 3, "comment"),
        ('a {\n  content: "open\n}', 2, "string"),
        ("a {\n  content: 'open", 2, "string"),
        ("a {}\n}\n", 2, "brace"),
        ("a {}\n\nb {\n  c: d;\n", 3, "brace"),
        ("a {\n  b {\n", 2, "brace"),
    ],
)
def test_errors_name_file_and_start_line(css: str, line: int, reason: str) -> None:
    """Each unterminated comment, string or brace error names the file and the line where it starts."""
    with pytest.raises(CleanError) as info:
        format_css(css, path="core.css")
    message = str(info.value)
    assert "core.css" in message
    assert f"line {line}:" in message
    assert reason in message


def test_escaped_quote_does_not_end_string() -> None:
    """An escaped quote and an escaped line break stay inside the string."""
    assert format_css('a{content:"x\\"y\\\nz"}') == 'a {\n\tcontent: "x\\"y\\\nz";\n}\n'


def test_selector_list_layout() -> None:
    """One selector per line, comma attached, ` {` after the last."""
    assert format_css("h1 ,h2\n,  h3{color:red}") == "h1,\nh2,\nh3 {\n\tcolor: red;\n}\n"


def test_commas_in_parentheses_and_brackets_stay() -> None:
    """Commas inside ``:is()`` and attribute selectors do not split the list."""
    css = ':is(h1,  h2) p ,a[title="a,b"] , [x=y,z]{color:red}'
    assert format_css(css) == ':is(h1, h2) p,\na[title="a,b"],\n[x=y,z] {\n\tcolor: red;\n}\n'


def test_declaration_layout_and_missing_semicolon() -> None:
    """Declarations are ``name: value;`` and the last one gets its ``;``."""
    assert format_css("a{ color : red ;margin:0   auto }") == "a {\n\tcolor: red;\n\tmargin: 0 auto;\n}\n"


def test_property_case_and_custom_property() -> None:
    """Names are lower-cased, ``--custom`` names and values keep their case."""
    assert format_css("a{COLOR:Red;--Main-Color:BLUE}") == "a {\n\tcolor: Red;\n\t--Main-Color: BLUE;\n}\n"


def test_repeated_property_kept_in_order() -> None:
    """Repeated properties are neither merged nor reordered."""
    assert format_css("a{b:1;c:2;b:3}") == "a {\n\tb: 1;\n\tc: 2;\n\tb: 3;\n}\n"


def test_blank_lines() -> None:
    """Rules are separated by one empty line, declarations by none, none after ``{`` or before ``}``."""
    css = "\n\na{\n\n b:1;\n\n c:2\n\n}\n\n\n\nb{}\nc{d:e}\n"
    assert format_css(css) == "a {\n\tb: 1;\n\tc: 2;\n}\n\nb {\n}\n\nc {\n\td: e;\n}\n"


@pytest.mark.parametrize("important", ["!important", "!  IMPORTANT", " ! Important ", "\n!\timportant"])
def test_important(important: str) -> None:
    """``!important`` is written as one space and ``!important`` before ``;``."""
    assert format_css(f"a{{color:red{important}}}") == "a {\n\tcolor: red !important;\n}\n"


def test_comment_placement() -> None:
    """Comments take the indentation of the next item, or of the closing brace when none follows."""
    css = "/*  lead\n*/a{/* one */b:1;/*two*/\nc:2;/* last */}\n/* end */"
    assert format_css(css) == (
        "/* lead */\na {\n\t/* one */\n\tb: 1;\n\t/* two */\n\tc: 2;\n\n/* last */\n}\n\n/* end */\n"
    )


def test_trailing_comment_in_nested_block() -> None:
    """A trailing comment in an at-rule block sits at the indentation of the closing brace."""
    assert format_css("@media print{a{b:1}/*x*/}") == "@media print {\n\ta {\n\t\tb: 1;\n\t}\n\n/* x */\n}\n"


def test_inline_comment_kept_in_value_and_selector() -> None:
    """A comment inside a value or a selector is kept as written."""
    assert format_css("a /*s*/ b{margin:1px /*  v  */  2px}") == "a /*s*/ b {\n\tmargin: 1px /*  v  */ 2px;\n}\n"


def test_media_and_supports_nesting() -> None:
    """Block at-rules indent their rules one level."""
    css = "@media  screen and (min-width:1px){@supports (display:grid){a{b:c}}}"
    assert format_css(css) == (
        "@media screen and (min-width:1px) {\n\t@supports (display:grid) {\n\t\ta {\n\t\t\tb: c;\n\t\t}\n\t}\n}\n"
    )


def test_font_face_and_page() -> None:
    """``@font-face`` and ``@page`` blocks hold declarations."""
    css = '@font-face{font-family:"A  B";SRC:url(a.woff)}@page :first{margin:1em}'
    assert format_css(css) == (
        '@font-face {\n\tfont-family: "A  B";\n\tsrc: url(a.woff);\n}\n\n@page :first {\n\tmargin: 1em;\n}\n'
    )


def test_statement_at_rules() -> None:
    """``@charset``, ``@import`` and ``@namespace`` take one line each, ending with ``;``."""
    css = '@charset "utf-8" ;\n@import   url(a.css)\n screen;@namespace svg url(http://x/y);a{b:c}'
    assert format_css(css) == (
        '@charset "utf-8";\n\n@import url(a.css) screen;\n\n@namespace svg url(http://x/y);\n\na {\n\tb: c;\n}\n'
    )


def test_string_and_url_whitespace_kept() -> None:
    """Whitespace inside strings and ``url()`` arguments is untouched."""
    css = "a{b:url( x  y.png );c:'p  q';d:url(  'r  s' )}"
    assert format_css(css) == "a {\n\tb: url( x  y.png );\n\tc: 'p  q';\n\td: url( 'r  s' );\n}\n"


def test_nbsp_in_value_kept() -> None:
    """U+00A0 is not XML whitespace: it is neither collapsed nor stripped."""
    assert format_css(f"a{{content:x{_NBSP}{_NBSP}y {_NBSP}}}") == f"a {{\n\tcontent: x{_NBSP}{_NBSP}y {_NBSP};\n}}\n"


@pytest.mark.parametrize("css", ["", " \t\r\n ", "\n\n"])
def test_whitespace_only_gives_one_lf(css: str) -> None:
    """Whitespace-only input gives a single LF."""
    assert format_css(css) == "\n"
