# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Markup parsing and normalization for the ``clean`` and ``typogrify`` commands.

Notes:
-----
This module holds the attribute helpers (XML_Whitespace tokenizing, ``class`` and ``epub:type`` sorting, ``href``
percent-encoding), the input preparation, safe parsing (``parse_markup``) and normalization (``normalize_tree``).
"""

from __future__ import annotations

import re
import unicodedata
from html.entities import html5
from typing import TYPE_CHECKING
from urllib.parse import quote

from lxml import etree

from clet.errors import CleanError
from clet.i18n import translator
from clet.lib.xml_io import OPS_NS, XHTML_NS, XML_WHITESPACE, is_element

if TYPE_CHECKING:
    from pathlib import PurePath

    from clet.lib.xml_io import Element, ElementTree

_ = translator(__name__)

XML_WS = re.compile(r"[ \t\r\n]+")
_HREF_SAFE = ":/?#[]@!$&'()*+,;=%-._~"
_STRAY_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")


def _tokens(value: str) -> list[str]:
    """Split a value on XML_Whitespace only.

    Args:
        value: Attribute value.

    Returns:
        The non-empty tokens.
    """
    # Not str.split(): it would also split on U+00A0 and other Protected_Spaces.
    return [token for token in XML_WS.split(value) if token]


def _sort_class(value: str) -> str:
    """Sort ``class`` tokens case-insensitively, keeping duplicates and ``eoc`` last.

    Args:
        value: The ``class`` attribute value.

    Returns:
        The tokens joined by single spaces.
    """
    tokens = sorted(_tokens(value), key=lambda s: (s.casefold(), s))
    return " ".join([t for t in tokens if t != "eoc"] + [t for t in tokens if t == "eoc"])


def _sort_epub_type(value: str) -> str:
    """Sort ``epub:type`` tokens, those without a colon first.

    Args:
        value: The ``epub:type`` attribute value.

    Returns:
        The tokens joined by single spaces.
    """
    return " ".join(sorted(_tokens(value), key=lambda s: (":" in s, s.casefold(), s)))


def epub_types(element: Element) -> list[str]:
    """Return the ``epub:type`` tokens of an element (split on XML_Whitespace only, case kept).

    Args:
        element: The element.

    Returns:
        The non-empty tokens.
    """
    return _tokens(element.get(f"{{{OPS_NS}}}type", ""))


def xhtml_body(root: Element) -> Element | None:
    """Return the XHTML ``body`` child of the root, if any.

    Args:
        root: The document root.

    Returns:
        The ``body`` element, or ``None``.
    """
    return next((child for child in root if child.tag == f"{{{XHTML_NS}}}body"), None)


def encode_href(value: str) -> str:
    """Percent-encode an ``href`` value, keeping existing escapes.

    Args:
        value: The ``href`` attribute value.

    Returns:
        The value with stray ``%`` escaped and unsafe characters encoded in uppercase hex.
    """
    return quote(_STRAY_PERCENT.sub("%25", value), safe=_HREF_SAFE)


def _entity_value(chars: str) -> str:
    """Escape an entity replacement text for a DTD literal.

    Args:
        chars: The characters the entity stands for.

    Returns:
        Character references; ``&`` and ``<`` are double-escaped so that they survive as references.
    """
    return "".join({"&": "&#38;#38;", "<": "&#38;#60;"}.get(c) or f"&#x{ord(c):X};" for c in chars)


def _build_xhtml_doctype() -> str:
    """Build the one-line doctype declaring every HTML named entity except the XML predefined five.

    Returns:
        The doctype, without any line feed.
    """
    predefined = {"amp", "lt", "gt", "quot", "apos"}
    decls = "".join(
        f'<!ENTITY {name[:-1]} "{_entity_value(chars)}">'
        for name, chars in sorted(html5.items())
        if name.endswith(";") and name[:-1] not in predefined
    )
    return f"<!DOCTYPE html [{decls}]>"


_XHTML_DOCTYPE = _build_xhtml_doctype()

_XML_DECL = re.compile(r"<\?xml[ \t\r\n].*?\?>", re.DOTALL)
# The prolog ends at the first start tag: "<" followed by a name start character.
_ROOT_START = re.compile(r"<[^\W\d]|<:")
# ponytail: the doctype is matched by a regex limited to the prolog; a "]" inside a quoted literal
# of the internal subset, or a "<!DOCTYPE" inside a prolog comment, ends the match early.
# Upgrade path: a small scanner. Internal-subset entities are dropped along with the doctype.
_DOCTYPE = re.compile(r"<!DOCTYPE[^\[>]*(?:\[.*?\][ \t\r\n]*)?>", re.DOTALL)


def _blank(match: re.Match[str]) -> str:
    """Replace matched text by its own line feeds so that line numbers stay.

    Args:
        match: The match to blank.

    Returns:
        One LF per LF in the match.
    """
    return "\n" * match.group().count("\n")


def _prepare(text: str, *, xhtml: bool) -> str:
    """Prepare markup for parsing, keeping line numbers.

    Args:
        text: The file text.
        xhtml: Whether the file is ``.xhtml``.

    Returns:
        The text without XML declaration and, for XHTML, with its doctype replaced by ``_XHTML_DOCTYPE``.
    """
    if match := _XML_DECL.match(text):
        text = _blank(match) + text[match.end() :]
    if not xhtml:
        return text
    root = _ROOT_START.search(text)
    end = root.start() if root else len(text)
    return _XHTML_DOCTYPE + _DOCTYPE.sub(_blank, text[:end], count=1) + text[end:]


def _nfc(value: str | None) -> str | None:
    """Normalize a string to NFC.

    Args:
        value: The string, or None.

    Returns:
        The NFC string, or None.
    """
    return None if value is None else unicodedata.normalize("NFC", value)


def _normalize_attributes(node: Element, path: PurePath, *, xhtml: bool) -> None:
    """Normalize the attributes of one element in place, keeping their order.

    Args:
        node: The element.
        path: The file path, for error messages.
        xhtml: Whether the file is ``.xhtml``.

    Raises:
        CleanError: If two attributes of an XHTML element clash once lower-cased.
    """
    lower = xhtml and etree.QName(node).namespace == XHTML_NS
    result: dict[str, str] = {}
    for name, text in node.attrib.items():
        key, raw = str(name), str(text)
        value = (_nfc(raw) or "").strip(XML_WHITESPACE)
        qname = etree.QName(key)
        local = qname.localname.lower() if lower else qname.localname
        if local == "href":
            value = encode_href(value)
        if lower:
            key = f"{{{qname.namespace}}}{local}" if qname.namespace else local
        if xhtml and key == f"{{{OPS_NS}}}type":
            value = _sort_epub_type(value)
        elif xhtml and key == "class":
            value = _sort_class(value)
        if key in result:
            raise CleanError(
                _("error.duplicate-attribute").format(path=path, line=node.sourceline, name=etree.QName(key).localname)
            )
        result[key] = value
    node.attrib.clear()
    for key, value in result.items():
        node.attrib[key] = value


def normalize_tree(tree: ElementTree, path: PurePath) -> None:
    """Normalize a parsed tree in place (NFC, attribute cleanup, XHTML lower-casing and token sorting).

    Args:
        tree: The tree from ``parse_markup``.
        path: The file path; a ``.xhtml`` suffix (any case) enables the XHTML-only steps.

    Raises:
        CleanError: If two attributes of an XHTML element clash once lower-cased.
    """
    xhtml = path.suffix.lower() == ".xhtml"
    root = tree.getroot()
    for node in (*root.itersiblings(preceding=True), *root.itersiblings()):  # prolog and epilog comments and PIs
        node.text = _nfc(node.text)
    for node in root.iter():
        node.text = _nfc(node.text)
        node.tail = _nfc(node.tail)
        if not is_element(node):
            continue  # comment or processing instruction
        _normalize_attributes(node, path, xhtml=xhtml)
        if xhtml and (qname := etree.QName(node)).namespace == XHTML_NS:
            node.tag = f"{{{XHTML_NS}}}{qname.localname.lower()}"


def parse_markup(path: PurePath, text: str) -> ElementTree:
    """Parse markup safely: strict, internal entities only, no network.

    Args:
        path: The file path; a ``.xhtml`` suffix (any case) enables the HTML entity doctype.
        text: The file text.

    Returns:
        The parsed tree.

    Raises:
        CleanError: If the text is not well-formed or holds an unresolved entity.
    """
    prepared = _prepare(text, xhtml=path.suffix.lower() == ".xhtml")
    parser = etree.XMLParser(
        recover=False,
        resolve_entities="internal",  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
        load_dtd=False,
        no_network=True,
        remove_blank_text=False,
    )
    try:
        root: Element = etree.fromstring(prepared.encode("utf-8"), parser)  # nosec B320
        tree = etree.ElementTree(root)
    except etree.XMLSyntaxError as error:
        raise CleanError(_("error.parse").format(path=path, line=error.lineno, reason=error.msg)) from error
    for node in tree.iter(etree.Entity):
        raise CleanError(_("error.entity").format(path=path, entity=node.text))  # an _Entity's text is "&name;"
    return tree
