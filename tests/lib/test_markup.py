# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.markup (attribute helpers, safe parsing, normalization)."""

# pyright: reportPrivateUsage=false

from __future__ import annotations

import re
import socket
import string
from pathlib import Path
from urllib.parse import unquote

import pytest
from helpers import xhtml_doc
from hypothesis import given, settings
from hypothesis import strategies as st

from clet.errors import CleanError
from clet.lib.cleaner import format_markup
from clet.lib.markup import _encode_href, _sort_class, _sort_epub_type
from clet.lib.xml_io import XHTML_NS

_ALLOWED = set(string.ascii_letters + string.digits + "-._~" + ":/?#[]@!$&'()*+,;=%")
_ESCAPE = re.compile(r"%[0-9A-Fa-f]{2}")
_STRAY = re.compile(r"%(?![0-9A-Fa-f]{2})")
_X = XHTML_NS
_XHTML = Path("a.xhtml")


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


def test_doctype_removed_from_xhtml() -> None:
    """Checks that the document type declaration is removed from XHTML."""
    text = f'<?xml version="1.0"?>\n<!DOCTYPE html>\n{xhtml_doc("<p/>")}'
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
        format_markup(xhtml_doc(f"<p>{reference}</p>"), path=_XHTML)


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
    text = f'<!DOCTYPE html SYSTEM "http://example.invalid/x.dtd">\n{xhtml_doc("<p>&foo;</p>")}'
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
        format_markup(xhtml_doc('\n<p ID="a" id="b">x</p>'), path=_XHTML)
