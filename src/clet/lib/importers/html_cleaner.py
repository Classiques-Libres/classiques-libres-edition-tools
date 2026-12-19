# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Turn downloaded HTML or plain text into clean XHTML block elements."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import lxml.html
from lxml import etree

from clet.errors import ImporterError
from clet.i18n import I18n
from clet.lib.typography.typography_registry import apply_typography
from clet.lib.xml_io import XHTML_NS

if TYPE_CHECKING:
    from clet.lib.xml_io import Element

logger = logging.getLogger(__name__)
t = I18n(__name__, None)
_ = t.gettranslation

ALLOWED_ATTRIBUTES = frozenset({"id", "class", "href", "title", "lang", "colspan", "rowspan"})
_DROPPED = frozenset({"script", "style", "img", "iframe"})
_FORM = frozenset(
    {
        "form",
        "input",
        "button",
        "select",
        "option",
        "optgroup",
        "textarea",
        "label",
        "fieldset",
        "legend",
        "datalist",
        "output",
    }
)
_LITERAL = frozenset({"pre", "code"})
_WIKISOURCE_NOISE_CLASSES = ("mw-editsection", "navbox", "toc")
_BLANK_LINES = re.compile(r"\n\s*\n")


def parse_html(data: bytes) -> lxml.html.HtmlElement:
    """Decode bytes as strict UTF-8 and parse them as (possibly malformed) HTML.

    Args:
        data: The downloaded document.

    Returns:
        The repaired ``html`` element.

    Raises:
        ImporterError: If ``data`` is not valid UTF-8.
    """
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ImporterError(_("error.not-utf8")) from e
    parser = lxml.html.HTMLParser(encoding="utf-8", no_network=True)
    return lxml.html.document_fromstring(data, parser=parser)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]


def clean_wikisource(root: lxml.html.HtmlElement) -> None:
    """Remove edit links, navigation boxes, tables of contents and scripts, in place.

    Args:
        root: The parsed Wikisource page.
    """
    classes = " or ".join(
        f"contains(concat(' ', normalize-space(@class), ' '), ' {c} ')" for c in _WIKISOURCE_NOISE_CLASSES
    )
    for el in root.xpath(f"//script | //*[@id='toc'] | //*[{classes}]"):
        el.drop_tree()


def to_xhtml(root: lxml.html.HtmlElement, language_tag: str) -> list[Element]:
    """Convert the children of ``body`` to XHTML-namespaced elements.

    Scripts, styles, images, iframes and form elements are removed, attributes are
    limited to a whitelist, and typography is applied to text outside ``pre``/``code``.

    Args:
        root: A parsed HTML document (or any element holding the content).
        language_tag: Book language, selecting the typography rules.

    Returns:
        The converted top-level elements.
    """
    body = root.find("body")
    holder = etree.Element("holder")
    images = _convert(body if body is not None else root, holder, language_tag, literal=False)
    if images:
        logger.warning("Dropped %d image(s): images are not downloaded", images)
    return list(holder)


def plain_text_to_paragraphs(text: str, language_tag: str) -> list[Element]:
    """Split plain text on blank lines into ``p`` elements.

    Args:
        text: Plain text.
        language_tag: Book language, selecting the typography rules.

    Returns:
        One XHTML ``p`` per non-empty block, whitespace collapsed.
    """
    paragraphs: list[Element] = []
    for block in _BLANK_LINES.split(text.replace("\r\n", "\n").replace("\r", "\n")):
        words = block.split()
        if words:
            p = etree.Element(f"{{{XHTML_NS}}}p")
            p.text = apply_typography(language_tag, " ".join(words))
            paragraphs.append(p)
    return paragraphs


def _append_text(dst: Element, text: str | None) -> None:
    """Append text after the last child of ``dst`` (or to its own text)."""
    if not text:
        return
    if len(dst):
        dst[-1].tail = (dst[-1].tail or "") + text
    else:
        dst.text = (dst.text or "") + text


def _convert(src: Element, dst: Element, language_tag: str, *, literal: bool) -> int:
    """Copy the content of ``src`` into ``dst``; returns the number of dropped images."""

    def typo(s: str | None) -> str | None:
        return s if s is None or literal else apply_typography(language_tag, s)

    images = 0
    _append_text(dst, typo(src.text))
    for child in src:
        tag = child.tag
        if isinstance(tag, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            if tag in _DROPPED or tag in _FORM:
                images += tag == "img"
            else:
                new = etree.SubElement(dst, f"{{{XHTML_NS}}}{tag}")
                for name, value in child.attrib.items():
                    if name in ALLOWED_ATTRIBUTES:
                        new.set(name, value)
                images += _convert(child, new, language_tag, literal=literal or tag in _LITERAL)
        _append_text(dst, typo(child.tail))
    return images
