# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.cleaner."""

# pyright: reportPrivateUsage=false

from __future__ import annotations

import os
import re
import socket
import string
import unicodedata
from pathlib import Path
from urllib.parse import unquote

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from lxml import etree

from clet.errors import CleanError
from clet.lib.cleaner import (
    _encode_href,
    _sort_class,
    _sort_epub_type,
    discover,
    format_markup,
    format_tree,
    normalize_tree,
    parse_markup,
    read_text,
    replace_file,
)

_ALLOWED = set(string.ascii_letters + string.digits + "-._~" + ":/?#[]@!$&'()*+,;=%")
_ESCAPE = re.compile(r"%[0-9A-Fa-f]{2}")
_STRAY = re.compile(r"%(?![0-9A-Fa-f]{2})")


# Property: href percent-encoding
@given(st.text())
@settings(max_examples=100)
def test_href_percent_encoding(value: str) -> None:
    """Checks that href values are percent-encoded without double-encoding existing escapes.

    Args:
        value: Arbitrary href text.
    """
    out = _encode_href(value)
    assert set(out) <= _ALLOWED
    assert all(escape in out for escape in _ESCAPE.findall(value))
    assert unquote(out) == unquote(_STRAY.sub("%25", value))
    assert _encode_href(out) == out


_TOKEN = st.one_of(
    st.just("eoc"),
    st.text(st.characters(exclude_characters=" \t\r\n", exclude_categories=["Cs"]), min_size=1, max_size=6),
    st.text(st.sampled_from("aAbB:\u00a0"), min_size=1, max_size=4),
)


# Property: Token sorting
@given(st.lists(_TOKEN, max_size=12), st.sampled_from([" ", "\t", "\n", " \r\n "]))
@settings(max_examples=100)
def test_token_sorting(tokens: list[str], sep: str) -> None:
    """Checks that class and epub:type tokens are sorted by the documented rules and joined by single spaces.

    Args:
        tokens: Tokens without XML_Whitespace.
        sep: XML_Whitespace separator used to build the attribute value.
    """
    value = sep.join(tokens)
    by_case = sorted(tokens, key=lambda s: (s.casefold(), s))
    expected_class = [x for x in by_case if x != "eoc"] + [x for x in by_case if x == "eoc"]
    expected_type = [x for x in by_case if ":" not in x] + [x for x in by_case if ":" in x]

    out_class = _sort_class(value)
    out_type = _sort_epub_type(value)

    assert out_class == " ".join(expected_class)
    assert out_type == " ".join(expected_type)
    assert sorted(out_class.split(" ")) == sorted(tokens) or not tokens
    assert sorted(out_type.split(" ")) == sorted(tokens) or not tokens
    assert _sort_class(out_class) == out_class
    assert _sort_epub_type(out_type) == out_type


_WS = st.text(st.sampled_from(" \t\r\n"), max_size=3)
_TEXT_ALPHABET = 'abcXYZé \t\r\n\u00a0\u202f\u2009&<>"«»\u0301'
_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;"}
_ATTR_ESCAPES = {**_ESCAPES, '"': "&quot;"}
_TOKENS = st.text(string.ascii_letters + "-", min_size=1, max_size=4)
_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'


def _escape(text: str, table: dict[str, str] = _ESCAPES) -> str:
    """Escape text with a naive test-side writer.

    Args:
        text: Raw text.
        table: Character to entity mapping.

    Returns:
        The escaped text.
    """
    return "".join(table.get(char, char) for char in text)


_PLAIN_TEXT = st.text(_TEXT_ALPHABET, min_size=1, max_size=12).map(_escape)
_COMMENT = st.text("abc \n", max_size=8).map(lambda s: f"<!--{s}-->")


@st.composite
def _attributes(draw: st.DrawFn) -> str:
    """Draw a random attribute string for an element.

    Args:
        draw: Hypothesis draw function.

    Returns:
        Attributes with a leading space each, in random order.
    """
    parts: list[str] = []
    for name in ("class", "epub:type", "href", "id"):
        if draw(st.booleans()):
            value = draw(st.lists(_TOKENS, max_size=3).map(" ".join))
            if name == "href":
                value = draw(st.text(string.ascii_letters + " %é/", max_size=8))
            parts.append(f' {name}="{_escape(draw(_WS) + value + draw(_WS), _ATTR_ESCAPES)}"')
    return "".join(draw(st.permutations(parts)))


@st.composite
def _element(draw: st.DrawFn, children: st.SearchStrategy[str], tags: tuple[str, ...]) -> str:
    """Draw a serialized element holding children separated by random whitespace.

    Args:
        draw: Hypothesis draw function.
        children: Strategy of serialized child nodes.
        tags: Allowed tag names.

    Returns:
        The element as XML text.
    """
    tag = draw(st.sampled_from(tags))
    attrs = draw(_attributes())
    if tag == "br":
        return f"<br{attrs}/>" if draw(st.booleans()) else f"<br{attrs}></br>"
    kids = draw(st.lists(children, max_size=4))
    body = draw(_WS) + "".join(kid + draw(_WS) for kid in kids)
    return f"<{tag}{attrs}>{body}</{tag}>"


_PROTECTED = st.sampled_from("\u00a0\u202f\u2009")


@st.composite
def _protected_snippet(draw: st.DrawFn) -> str:
    """Draw an element with a Protected_Space directly next to a start tag or an end tag.

    Args:
        draw: Hypothesis draw function.

    Returns:
        Serialized markup with a Protected_Space adjacent to at least one tag.
    """
    space = draw(_PROTECTED)
    return draw(
        st.sampled_from(
            [
                f"<p>{space}<i>a</i></p>",
                f"<p><i>a</i>{space}b</p>",
                f"<p>a{space}<em>b</em></p>",
                f"<p><span>a{space}</span>b</p>",
                f"<p>a <i>{space}b</i></p>",
            ]
        )
    )


def xhtml_documents(*, allow_pre: bool = True, force_protected: bool = False) -> st.SearchStrategy[str]:
    """Build the shared strategy of XHTML documents for the markup property tests.

    Args:
        allow_pre: Whether `pre` elements may appear.
        force_protected: Whether each document holds a Protected_Space directly next to a start or end tag.

    Returns:
        A strategy of XHTML documents written by a naive serializer.
    """
    tags = ("section", "div", "p", "i", "em", "span", "br") + (("pre",) if allow_pre else ())
    nodes = st.recursive(
        st.one_of(_PLAIN_TEXT, _COMMENT),
        lambda children: st.one_of(children, _element(children, tags)),
        max_leaves=15,
    )
    kids: st.SearchStrategy[list[str]] = st.lists(nodes, max_size=4)
    if force_protected:

        def insert(before: list[str], snippet: str, after: list[str]) -> list[str]:
            return [*before, snippet, *after]

        kids = st.builds(insert, kids, _protected_snippet(), kids)
    return kids.map(lambda items: f"<html {_NS}><body>{'\n'.join(items)}</body></html>")


# Property: Markup idempotence
@given(xhtml_documents())
@settings(max_examples=100)
def test_markup_idempotence(document: str) -> None:
    """Checks that formatting already formatted XHTML changes nothing (idempotence).

    Args:
        document: Generated XHTML document.
    """
    path = Path("a.xhtml")
    once = format_markup(document, path=path)
    assert format_markup(once, path=path) == once


def _text_content(markup: str) -> str:
    """Compute the text content of markup: text and tails only, entities resolved, whitespace collapsed.

    Args:
        markup: XHTML text.

    Returns:
        Text and tails in document order, NFC, XML_Whitespace around each `br` removed, runs collapsed, stripped.
    """
    parts: list[str] = []

    def walk(node: etree._Element) -> None:  # pyright: ignore[reportPrivateUsage]
        if not isinstance(node, etree._Comment | etree._ProcessingInstruction):
            if etree.QName(node).localname == "br":
                parts.append("\0")
            else:
                parts.append(node.text or "")
                for kid in node:
                    walk(kid)
        parts.append(node.tail or "")

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    walk(etree.fromstring(markup.encode(), parser))
    joined = re.sub(r"[ \t\r\n]*\0[ \t\r\n]*", "", "".join(parts))
    return re.sub(r"[ \t\r\n]+", " ", unicodedata.normalize("NFC", joined)).strip(" ")


# Property: Content invariant with protected spaces next to tags
@given(xhtml_documents(allow_pre=False, force_protected=True))
@settings(max_examples=100)
def test_content_invariant(document: str) -> None:
    """Checks that text content is preserved, including protected spaces next to tags.

    Args:
        document: Generated XHTML document without `pre`, with a Protected_Space next to a tag.
    """
    output = format_markup(document, path=Path("a.xhtml"))
    assert _text_content(output) == _text_content(document)


def _pre_texts(markup: str) -> list[str]:
    """Collect the NFC text content (comments excluded) of every `pre` element.

    Args:
        markup: XHTML text.

    Returns:
        One string per `pre`, in document order.
    """

    def text(node: etree._Element) -> str:  # pyright: ignore[reportPrivateUsage]
        out = [node.text or ""]
        for kid in node:
            if not isinstance(kid, etree._Comment | etree._ProcessingInstruction):
                out.append(text(kid))
            out.append(kid.tail or "")
        return "".join(out)

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    root = etree.fromstring(markup.encode(), parser)
    return [unicodedata.normalize("NFC", text(el)) for el in root.iter("{*}pre")]


# Property: Preserved text and Protected_Space sequence
@given(xhtml_documents(allow_pre=True))
@settings(max_examples=100)
def test_preserved_text_and_protected_spaces(document: str) -> None:
    """Checks that preserved elements and protected-space sequences survive formatting unchanged.

    Args:
        document: Generated XHTML document, possibly holding `pre` elements.
    """
    output = format_markup(document, path=Path("a.xhtml"))
    assert re.sub(r"[ \t\r\n]+", "", _text_content(output)) == re.sub(r"[ \t\r\n]+", "", _text_content(document))
    assert _pre_texts(output) == _pre_texts(document)


def _structure(markup: str) -> object:
    """Describe the tree of markup after the allowed changes (trimming, href, NFC, entities, case, tokens).

    Args:
        markup: XHTML text.

    Returns:
        A nested tuple of names, namespace URIs, normalized attributes, comments and PIs, in document order.
    """

    def attribute(name: str, value: str) -> tuple[str, str]:
        local = etree.QName(name).localname
        value = unicodedata.normalize("NFC", value).strip(" \t\r\n")
        if local == "href":
            value = _encode_href(value)
        elif name == "class":
            value = _sort_class(value)
        elif local == "type":
            value = _sort_epub_type(value)
        return name, value

    def describe(node: etree._Element) -> object:  # pyright: ignore[reportPrivateUsage]
        if isinstance(node, etree._Comment):
            return ("comment", unicodedata.normalize("NFC", node.text or ""))
        if isinstance(node, etree._ProcessingInstruction):
            return ("pi", node.target, unicodedata.normalize("NFC", node.text or ""))
        qname = etree.QName(node)
        attrs = sorted(attribute(str(k), str(v)) for k, v in node.attrib.items())
        return (qname.namespace, qname.localname.lower(), attrs, [describe(kid) for kid in node])

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    return describe(etree.fromstring(markup.encode(), parser))


# Property: Structure invariant and output format
@given(xhtml_documents())
@settings(max_examples=100)
def test_structure_invariant_and_output_format(document: str) -> None:
    """Checks that the tree structure is kept and the output ends with one LF, with no CR and no BOM.

    Args:
        document: Generated XHTML document.
    """
    output = format_markup(document, path=Path("a.xhtml"))
    assert output.startswith('<?xml version="1.0" encoding="utf-8"?>\n')
    assert output.endswith("\n")
    assert not output.endswith("\n\n")
    assert "\r" not in output
    assert not output.startswith("\ufeff")
    assert _structure(output) == _structure(document)


_X = "http://www.w3.org/1999/xhtml"
_DECL = '<?xml version="1.0" encoding="utf-8"?>\n'
_HEAD = f'{_DECL}<html xmlns="{_X}">\n\t<body>\n'
_TAIL = "\t</body>\n</html>\n"
_XHTML = Path("a.xhtml")


def _doc(body: str) -> str:
    """Wrap a body fragment in a minimal XHTML document.

    Args:
        body: Markup placed inside `body`.

    Returns:
        The document text.
    """
    return f'<html xmlns="{_X}"><body>{body}</body></html>'


def _fmt_body(body: str) -> str:
    """Format a body fragment and return only the lines inside `body`.

    Args:
        body: Markup placed inside `body`.

    Returns:
        The formatted lines between `<body>` and `</body>`, with their final LF.
    """
    out = format_markup(_doc(body), path=_XHTML)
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


def test_doctype_removed_from_xhtml() -> None:
    """Checks that the document type declaration is removed from XHTML."""
    text = f'<?xml version="1.0"?>\n<!DOCTYPE html>\n{_doc("<p/>")}'
    out = format_markup(text, path=_XHTML)
    assert "DOCTYPE" not in out
    assert out.split("\n")[1].startswith("<html")


@pytest.mark.parametrize("reference", ["&NBSP;", "&#0;", "&#xD800;", "&#1;"])
def test_invalid_reference_raises(reference: str) -> None:
    """Checks that unknown or XML-forbidden character references are rejected, naming the file.

    Args:
        reference: A reference that must be rejected.
    """
    with pytest.raises(CleanError, match=r"a\.xhtml"):
        format_markup(_doc(f"<p>{reference}</p>"), path=_XHTML)


def test_external_entity_raises_without_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Checks that external entities are rejected without reading their target or using the network.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
        tmp_path: Temporary directory.
    """

    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "socket", fail)
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET", encoding="utf-8")
    text = f'<!DOCTYPE r [<!ENTITY x SYSTEM "{secret.as_uri()}">]><r>&x;</r>'
    with pytest.raises(CleanError, match=r"a\.xml") as info:
        format_markup(text, path=Path("a.xml"))
    assert "TOPSECRET" not in str(info.value)
    assert "x" in str(info.value)


def test_external_dtd_with_undeclared_entity_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that an external DTD is neither read nor fetched.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
    """

    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "socket", fail)
    text = f'<!DOCTYPE html SYSTEM "http://example.invalid/x.dtd">\n{_doc("<p>&foo;</p>")}'
    with pytest.raises(CleanError, match=r"a\.xhtml"):
        format_markup(text, path=_XHTML)


def test_malformed_xml_names_the_line() -> None:
    """Checks that malformed XML is rejected, naming the file and the line."""
    with pytest.raises(CleanError, match=r"a\.xhtml.*line 3"):
        format_markup(f'<html xmlns="{_X}">\n<body>\n</html>', path=_XHTML)


def test_xhtml_lower_casing_keeps_other_namespaces() -> None:
    """Checks that XHTML names are lower-cased while other namespaces keep their case."""
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><linearGradient/></svg>'
    out = format_markup(f'<HTML xmlns="{_X}"><BODY CLASS="b a">{svg}</BODY></HTML>', path=_XHTML)
    assert '<body class="a b">' in out
    assert '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">' in out
    assert "<linearGradient/>" in out
    assert "<html" in out
    assert "<HTML" not in out


def test_duplicate_attribute_after_lower_casing_raises() -> None:
    """Checks that lower-casing attribute names into a duplicate raises an error."""
    with pytest.raises(CleanError, match=r"a\.xhtml.*line 2.*\bid\b"):
        format_markup(_doc('\n<p ID="a" id="b">x</p>'), path=_XHTML)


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
    out = format_markup(_doc(body), path=_XHTML)
    source = _doc(body).replace("&#160;", "\u00a0")
    assert [c for c in out if c in _PROTECTED_CHARS] == [c for c in source if c in _PROTECTED_CHARS]
    assert _protected_adjacency(out) == _protected_adjacency(source)
    assert "</i>\u00a0:" in out
    assert "<span>\u00a0x\u202f</span>" in out


def _touch(path: Path, content: str = "x") -> Path:
    """Create a file and its parents.

    Args:
        path: The file to create.
        content: Its text.

    Returns:
        The path.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_discover_missing_target(tmp_path: Path) -> None:
    """Checks that a missing target is reported."""
    result = discover([tmp_path / "nope"])
    assert result.missing == [tmp_path / "nope"]
    assert result.files == []


def test_discover_skips_dotted_subdirectory(tmp_path: Path) -> None:
    """Checks that hidden subdirectories below a target directory are skipped."""
    kept = _touch(tmp_path / "a" / "one.xhtml")
    _touch(tmp_path / ".git" / "two.xhtml")
    _touch(tmp_path / "a" / ".cache" / "three.css")
    assert discover([tmp_path]).files == [kept.resolve()]


def test_discover_dotted_directory_target_is_processed(tmp_path: Path) -> None:
    """Checks that a hidden target directory is itself processed."""
    kept = _touch(tmp_path / ".hidden" / "one.css")
    _touch(tmp_path / ".hidden" / ".sub" / "two.css")
    assert discover([tmp_path / ".hidden"]).files == [kept.resolve()]


def test_discover_dotted_file_target_is_processed(tmp_path: Path) -> None:
    """Checks that a hidden supported file given as a target is processed."""
    target = _touch(tmp_path / ".one.xhtml")
    assert discover([target]).files == [target.resolve()]


def test_discover_unsupported_file(tmp_path: Path) -> None:
    """Checks that unsupported files are skipped with a warning."""
    target = _touch(tmp_path / "a.txt")
    _touch(tmp_path / "d" / "b.txt")
    assert discover([target]).skipped == [target]
    result = discover([tmp_path / "d"])
    assert result.files == result.skipped == []


def test_discover_suffix_case_insensitive(tmp_path: Path) -> None:
    """Checks that supported suffixes are matched case-insensitively."""
    upper = _touch(tmp_path / "A.XHTML")
    mixed = _touch(tmp_path / "d" / "b.Css")
    assert discover([upper, tmp_path / "d"]).files == sorted([upper.resolve(), mixed.resolve()])


def test_discover_deduplicates_overlap(tmp_path: Path) -> None:
    """Checks that a file reached through several targets is processed once."""
    target = _touch(tmp_path / "d" / "a.xhtml")
    result = discover([tmp_path, tmp_path / "d", target, tmp_path / "d" / ".." / "d" / "a.xhtml"])
    assert result.files == [target.resolve()]


def test_discover_order_independent(tmp_path: Path) -> None:
    """Checks that files are processed in sorted path order, whatever the order of the targets."""
    first = _touch(tmp_path / "b" / "z.css")
    second = _touch(tmp_path / "a" / "y.xml")
    forward = discover([first, second, tmp_path])
    backward = discover([tmp_path, second, first])
    assert forward.files == backward.files == sorted([first.resolve(), second.resolve()])


def test_discover_custom_suffixes_skip_css(tmp_path: Path) -> None:
    """Checks that `suffixes` limits directory walks and lists an excluded file Target as skipped."""
    xhtml = _touch(tmp_path / "d" / "a.xhtml")
    css = _touch(tmp_path / "d" / "b.css")
    only = frozenset({".xhtml"})
    assert discover([tmp_path / "d"], only).files == [xhtml.resolve()]
    result = discover([css], only)
    assert result.files == []
    assert result.skipped == [css]


def test_format_tree_matches_format_markup() -> None:
    """Checks that `parse_markup` + `normalize_tree` + `format_tree` equals `format_markup`."""
    text = f'<HTML xmlns="{_X}"><BODY CLASS="b a"><p>  Hi&nbsp;<i>you</i> <br/> x</p></BODY></HTML>'
    tree = parse_markup(_XHTML, text)
    normalize_tree(tree, _XHTML)
    assert format_tree(tree, path=_XHTML) == format_markup(text, path=_XHTML)


def test_read_text_removes_single_bom(tmp_path: Path) -> None:
    """Checks that exactly one leading byte order mark is removed."""
    path = tmp_path / "a.css"
    path.write_bytes(b"\xef\xbb\xbfa{}")
    text, data = read_text(path)
    assert text == "a{}"
    assert data == b"\xef\xbb\xbfa{}"


def test_read_text_keeps_second_bom(tmp_path: Path) -> None:
    """Checks that a second leading byte order mark is kept."""
    path = tmp_path / "a.css"
    path.write_bytes(b"\xef\xbb\xbf\xef\xbb\xbfa")
    assert read_text(path)[0] == "\ufeffa"


def test_read_text_keeps_crlf(tmp_path: Path) -> None:
    """Checks that CR and LF characters are read exactly as stored."""
    path = tmp_path / "a.css"
    path.write_bytes(b"a\r\nb\rc\n")
    assert read_text(path)[0] == "a\r\nb\rc\n"


def test_read_text_invalid_utf8_names_offset(tmp_path: Path) -> None:
    """Checks that invalid UTF-8 is reported with the file and the offset of the first bad byte."""
    path = tmp_path / "a.css"
    path.write_bytes(b"abc\xff")
    with pytest.raises(CleanError) as info:
        read_text(path)
    assert str(path) in str(info.value)
    assert "3" in str(info.value)


def test_read_text_unreadable_names_cause(tmp_path: Path) -> None:
    """Checks that an unreadable file is reported with the file and the operating system cause."""
    path = tmp_path / "gone.css"
    with pytest.raises(CleanError) as info:
        read_text(path)
    assert str(path) in str(info.value)
    assert os.strerror(2) in str(info.value)


def test_replace_file_content_and_mode(tmp_path: Path) -> None:
    """Checks that a replaced file gets the new content and keeps its permission bits."""
    path = _touch(tmp_path / "a.css", "old")
    path.chmod(0o640)
    replace_file(path, "néw".encode())
    assert path.read_bytes() == "néw".encode()
    assert path.stat().st_mode & 0o777 == 0o640
    assert [p.name for p in tmp_path.iterdir()] == ["a.css"]


def test_replace_file_failure_leaves_target_and_no_temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that a failed write keeps the old content and leaves no temporary file."""
    path = _touch(tmp_path / "a.css", "old")

    def fail(self: Path, target: Path) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(CleanError) as info:
        replace_file(path, b"new")
    assert str(path) in str(info.value)
    assert "No space left on device" in str(info.value)
    assert path.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["a.css"]
