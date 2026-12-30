# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.markup_writer (layout of the Formatted_Output)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from helpers import xhtml_doc

from clet.errors import CleanError
from clet.lib.cleaner import format_markup
from clet.lib.markup import normalize_tree, parse_markup
from clet.lib.markup_writer import format_tree
from clet.lib.xml_io import XHTML_NS

_X = XHTML_NS
_DECL = '<?xml version="1.0" encoding="utf-8"?>\n'
_HEAD = f'{_DECL}<html xmlns="{_X}">\n\t<body>\n'
_TAIL = "\t</body>\n</html>\n"
_XHTML = Path("a.xhtml")


def _fmt_body(body: str) -> str:
    """Format a body fragment and return only the lines inside `body`.

    Args:
        body: Markup placed inside `body`.

    Returns:
        The formatted lines between `<body>` and `</body>`, with their final LF.
    """
    out = format_markup(xhtml_doc(body), path=_XHTML)
    assert out.startswith(_HEAD)
    assert out.endswith(_TAIL)
    return out.removeprefix(_HEAD).removesuffix(_TAIL)


def test_indentation_and_self_closing() -> None:
    """Checks the XML declaration, tab indentation and self-closing empty elements."""
    out = format_markup(
        f'<?xml version="1.0"?>\n<html xmlns="{_X}">\n <body>\n\n <section> <p/> </section>\n</body></html>',
        path=_XHTML,
    )
    assert (
        out == f'{_DECL}<html xmlns="{_X}">\n\t<body>\n\t\t<section>\n\t\t\t<p/>\n\t\t</section>\n\t</body>\n</html>\n'
    )


def test_mixed_content_line_and_whitespace_strip() -> None:
    """Checks that mixed content stays on one line, with whitespace runs collapsed and the ends trimmed."""
    assert _fmt_body("<p>  Hello \n <i> a \t b </i>  world  </p>") == "\t\t<p>Hello <i> a b </i> world</p>\n"


def test_br_rule() -> None:
    """Checks that whitespace around `br` is removed and a line break plus indentation follows it."""
    assert _fmt_body("<p>a<br/>b</p>") == "\t\t<p>a<br/>\n\t\t\tb</p>\n"
    assert _fmt_body("<p>a <br/> b</p>") == "\t\t<p>a<br/>\n\t\t\tb</p>\n"
    assert _fmt_body("<p>a<br/></p>") == "\t\t<p>a<br/></p>\n"
    assert _fmt_body("<p>a <br/> </p>") == "\t\t<p>a <br/></p>\n"


def test_comments_and_processing_instructions() -> None:
    """Checks that comments and processing instructions are kept in document order."""
    text = f'<!--  one  --><?pi  data ?><html xmlns="{_X}"><body><!--  two  -->\n<?target x?></body></html><!-- end -->'
    out = format_markup(text, path=_XHTML)
    assert out.split("\n") == [
        _DECL.strip(),
        "<!--  one  -->",
        "<?pi data ?>",
        f'<html xmlns="{_X}">',
        "\t<body>",
        "\t\t<!--  two  -->",
        "\t\t<?target x?>",
        "\t</body>",
        "</html>",
        "<!-- end -->",
        "",
    ]


def test_attribute_strip_and_href_encoding() -> None:
    """Checks that attribute values are trimmed and href values are percent-encoded."""
    out = _fmt_body('<p id="  a  b \n" title=" t ">x</p>\n<p><a href=" a b/é%zz%41 ">x</a></p>')
    assert '<p id="a  b" title="t">x</p>' in out
    assert 'href="a%20b/%C3%A9%25zz%41"' in out


def test_adjacent_children_stay_on_one_line() -> None:
    """Checks that adjacent inline children stay on one line."""
    assert _fmt_body("<p><i>a</i><b>b</b></p>") == "\t\t<p><i>a</i><b>b</b></p>\n"


def test_entities_become_characters() -> None:
    """Checks that character references become characters, except `&` and `<`, which stay escaped."""
    out = _fmt_body('<p title="x&nbsp;y&#38;z&#xA0;">a&nbsp;b &#160;c&#xA0;d &acE; e &#38; &#60;</p>\n<!-- &nbsp; -->')
    paragraph = '\t\t<p title="x\u00a0y&amp;z\u00a0">a\u00a0b \u00a0c\u00a0d \u223e\u0333 e &amp; &lt;</p>\n'
    assert out == f"{paragraph}\t\t<!-- &nbsp; -->\n"


def test_attribute_and_namespace_order() -> None:
    """Checks that namespace declarations come first and attributes are sorted by namespace and name."""
    ops = "http://www.idpf.org/2007/ops"
    text = (
        f'<html xmlns:epub="{ops}" xmlns="{_X}"><body>'
        '<p xml:lang="fr" id="b" epub:type="z a" lang="fr" class="c">x</p></body></html>'
    )
    out = format_markup(text, path=_XHTML)
    assert f'<html xmlns:epub="{ops}" xmlns="{_X}">' in out
    assert '<p class="c" id="b" lang="fr" epub:type="a z" xml:lang="fr">x</p>' in out
    other = format_markup('<r b="1" a="2"/>', path=Path("a.xml"))
    assert '<r b="1" a="2"/>' in other


def test_opf_and_ncx_keep_doctype() -> None:
    """Checks that OPF and NCX files keep their document type declaration."""
    ncx = '<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">'
    out = format_markup(f"{ncx}<ncx/>", path=Path("toc.ncx"))
    assert out == f"{_DECL}{ncx}\n<ncx/>\n"
    out = format_markup('<!DOCTYPE package SYSTEM "x.dtd"><package/>', path=Path("a.opf"))
    assert out == f'{_DECL}<!DOCTYPE package SYSTEM "x.dtd">\n<package/>\n'


def test_svg_style_formatted() -> None:
    """Checks that SVG style text is formatted as CSS and indented under the style element."""
    svg = 'xmlns="http://www.w3.org/2000/svg"'
    out = format_markup(f"<svg {svg}><style>a{{color:red}}</style>\n<style> \n </style></svg>", path=Path("a.svg"))
    lines = out.split("\n")
    assert lines[2:3] == ["\t<style>"]
    end = lines.index("\t</style>")
    assert end > 3
    assert all(line.startswith("\t\t") for line in lines[3:end] if line)
    assert "color" in "".join(lines[3:end])
    assert "\t<style/>" in lines


def test_svg_style_css_error_names_line() -> None:
    """Checks that invalid CSS in an SVG style element raises an error naming the file and the line."""
    text = '<svg xmlns="http://www.w3.org/2000/svg">\n<style>a{</style></svg>'
    with pytest.raises(CleanError, match=r"a\.svg.*line 2"):
        format_markup(text, path=Path("a.svg"))


_PROTECTED_CHARS = "\u00a0\u202f\u2009"


def _protected_adjacency(markup: str) -> list[tuple[str, str, str]]:
    """List each Protected_Space with the tags directly before and after it.

    Args:
        markup: Markup text.

    Returns:
        One `(character, tag before or "", tag after or "")` per Protected_Space, in order.
    """
    result: list[tuple[str, str, str]] = []
    for i, char in enumerate(markup):
        if char in _PROTECTED_CHARS:
            before = re.search(r"<[^<>]+>$", markup[:i])
            after = re.match(r"<[^<>]+>", markup[i + 1 :])
            result.append((char, before.group() if before else "", after.group() if after else ""))
    return result


def test_french_chapter_keeps_protected_spaces() -> None:
    """Checks that protected spaces keep their place next to tags in a French chapter."""
    body = (
        "<p>Il dit&#160;: «\u00a0Bonjour\u202f» <i>texte</i>&#160;: vraiment\u00a0? Oui\u00a0; non\u00a0!</p>\n"
        "<p>«\u202fAh\u00a0!\u202f» <span>\u00a0x\u202f</span><em>\u2009y</em></p>"
    )
    out = format_markup(xhtml_doc(body), path=_XHTML)
    source = xhtml_doc(body).replace("&#160;", "\u00a0")
    assert [c for c in out if c in _PROTECTED_CHARS] == [c for c in source if c in _PROTECTED_CHARS]
    assert _protected_adjacency(out) == _protected_adjacency(source)
    assert "</i>\u00a0:" in out
    assert "<span>\u00a0x\u202f</span>" in out


def test_format_tree_matches_format_markup() -> None:
    """Checks that `parse_markup` + `normalize_tree` + `format_tree` equals `format_markup`."""
    text = f'<HTML xmlns="{_X}"><BODY CLASS="b a"><p>  Hi&nbsp;<i>you</i> <br/> x</p></BODY></HTML>'
    tree = parse_markup(_XHTML, text)
    normalize_tree(tree, _XHTML)
    assert format_tree(tree, path=_XHTML) == format_markup(text, path=_XHTML)
