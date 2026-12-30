# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Markup serializer for the ``clean`` and ``typogrify`` commands.

Notes:
-----
This module writes a parsed, normalized tree (see ``clet.lib.markup``) as the Formatted_Output (``format_tree``):
one node per line, tab indentation, Mixed_Content_Elements on one line, Preserved_Elements verbatim.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING

from lxml import etree

from clet.errors import CleanError
from clet.i18n import translator
from clet.lib.css_formatter import format_css
from clet.lib.markup import XML_WS
from clet.lib.xml_io import SVG_NS, XML_NS, XML_WHITESPACE, is_element, local_name

if TYPE_CHECKING:
    from pathlib import PurePath

    from clet.lib.xml_io import Element, ElementTree

_ = translator(__name__)

_TAB = "\t"


@dataclass(frozen=True)
class _Context:
    """What the serializer needs to know about the file.

    Attributes:
        path: The file path, for error messages.
        xhtml: Whether the file is ``.xhtml`` (attributes are sorted).
        svg: Whether the file is ``.svg`` (``style`` elements hold formatted CSS).
    """

    path: PurePath
    xhtml: bool
    svg: bool


def _escape_text(value: str) -> str:
    """Escape character data.

    Args:
        value: The text.

    Returns:
        The text with ``&``, ``<``, ``>`` after ``]]`` and CR escaped.
    """
    return value.replace("&", "&amp;").replace("<", "&lt;").replace("]]>", "]]&gt;").replace("\r", "&#13;")


def _escape_attr(value: str) -> str:
    """Escape an attribute value for double quotes.

    Args:
        value: The attribute value.

    Returns:
        The value with ``&``, ``<``, ``"``, TAB, LF and CR escaped.
    """
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace('"', "&quot;")
        .replace("\t", "&#9;")
        .replace("\n", "&#10;")
        .replace("\r", "&#13;")
    )


def _name(node: Element) -> str:
    """Return the qualified name of an element.

    Args:
        node: The element.

    Returns:
        ``prefix:local`` or ``local``.
    """
    return f"{node.prefix}:{local_name(node)}" if node.prefix else local_name(node)


def _special(node: Element) -> str:
    """Serialize a comment or processing instruction, text unchanged.

    Args:
        node: The comment or processing instruction.

    Returns:
        Its markup.
    """
    if isinstance(node, etree._ProcessingInstruction):  # pyright: ignore[reportPrivateUsage]
        body = f"{node.target} {node.text}" if node.text else str(node.target)
        return f"<?{body}?>"
    return f"<!--{node.text or ''}-->"


def _start_tag(node: Element, ctx: _Context, *, empty: bool) -> str:
    """Build the start tag of an element.

    Args:
        node: The element.
        ctx: The file context.
        empty: Whether to self-close the tag.

    Returns:
        The tag with own namespace declarations first, then the attributes.
    """
    parent = node.getparent()
    inherited: set[tuple[str | None, str]] = set(parent.nsmap.items()) if parent is not None else set()
    parts = [_name(node)]
    for prefix, uri in node.nsmap.items():
        if (prefix, uri) not in inherited:
            parts.append(f'xmlns{f":{prefix}" if prefix else ""}="{_escape_attr(str(uri))}"')
    prefixes = {XML_NS: "xml"}
    prefixes.update({str(uri): str(prefix) for prefix, uri in reversed(node.nsmap.items()) if prefix})
    items = [(etree.QName(str(key)), str(value)) for key, value in node.attrib.items()]
    if ctx.xhtml:
        items.sort(key=lambda item: (item[0].namespace or "", item[0].localname))
    for qname, value in items:
        name = f"{prefixes[qname.namespace]}:{qname.localname}" if qname.namespace else qname.localname
        parts.append(f'{name}="{_escape_attr(value)}"')
    return f"<{' '.join(parts)}{'/' if empty else ''}>"


def _has_text(value: str | None) -> bool:
    """Tell whether a string holds a character other than XML_Whitespace.

    Args:
        value: The string, or None.

    Returns:
        True if it does.
    """
    return bool((value or "").strip(XML_WHITESPACE))


def _is_preserved(node: Element) -> bool:
    """Tell whether an element is a Preserved_Element.

    Args:
        node: The element.

    Returns:
        True for ``pre`` and for ``xml:space="preserve"``.
    """
    return local_name(node) == "pre" or node.get(f"{{{XML_NS}}}space") == "preserve"


def is_mixed(node: Element) -> bool:
    """Tell whether an element is a Mixed_Content_Element (refined definition).

    Args:
        node: The element.

    Returns:
        True if it has non-whitespace text or tail, or two consecutive child nodes with no whitespace between.
    """
    kids = list(node)
    if _has_text(node.text) or any(_has_text(kid.tail) for kid in kids):
        return True
    # ponytail: a br always counts as adjacent to its next sibling, since the br rule writes a line break
    # there and the element would otherwise turn into a Block_Element when formatted again.
    return any(not a.tail or local_name(a) == "br" for a, _b in pairwise(kids))


def _raw(node: Element, ctx: _Context) -> str:
    """Serialize a node with its content verbatim.

    Args:
        node: The node.
        ctx: The file context.

    Returns:
        The markup, without the tail.
    """
    if not is_element(node):
        return _special(node)
    if not node.text and len(node) == 0:
        return _start_tag(node, ctx, empty=True)
    out = [_start_tag(node, ctx, empty=False), _escape_text(node.text or "")]
    for kid in node:
        out += [_raw(kid, ctx), _escape_text(kid.tail or "")]
    out.append(f"</{_name(node)}>")
    return "".join(out)


def _text_token(value: str) -> list[str]:
    """Build a text token with XML_Whitespace runs collapsed.

    Args:
        value: The text.

    Returns:
        The token ``["text", escaped text]``.
    """
    return ["text", _escape_text(XML_WS.sub(" ", value))]


def _flatten(node: Element, ctx: _Context) -> list[list[str]]:
    """Flatten a node into ``[kind, text]`` tokens; kind is ``tag``, ``br`` (ends a br) or ``text``.

    Args:
        node: The node.
        ctx: The file context.

    Returns:
        The tokens, without the tail.
    """
    if not is_element(node) or _is_preserved(node):
        return [["tag", _raw(node, ctx)]]
    kind = "br" if local_name(node) == "br" else "tag"
    if not node.text and len(node) == 0:
        return [[kind, _start_tag(node, ctx, empty=True)]]
    tokens = [["tag", _start_tag(node, ctx, empty=False)]]
    if node.text:
        tokens.append(_text_token(node.text))
    for kid in node:
        tokens += _flatten(kid, ctx)
        if kid.tail:
            tokens.append(_text_token(kid.tail))
    tokens.append([kind, f"</{_name(node)}>"])
    return tokens


def _inline(node: Element, depth: int, ctx: _Context) -> str:
    """Serialize a Mixed_Content_Element on one line (plus the ``br`` line breaks).

    Args:
        node: The element.
        depth: Its depth.
        ctx: The file context.

    Returns:
        The line, indented.
    """
    tokens = _flatten(node, ctx)
    if tokens[1][0] == "text":
        tokens[1][1] = tokens[1][1].lstrip(" ")
    if tokens[-2][0] == "text":
        tokens[-2][1] = tokens[-2][1].rstrip(" ")
    for i, token in enumerate(tokens):
        if token[0] != "br" or not any(kind != "text" or text.strip(" ") for kind, text in tokens[i + 1 : -1]):
            continue
        if tokens[i - 1][0] == "text":
            tokens[i - 1][1] = tokens[i - 1][1].rstrip(" ")
        if tokens[i + 1][0] == "text":
            tokens[i + 1][1] = tokens[i + 1][1].lstrip(" ")
        token[1] += "\n" + _TAB * (depth + 1)
    return _TAB * depth + "".join(text for _kind, text in tokens)


def _write_style(node: Element, depth: int, ctx: _Context, lines: list[str]) -> None:
    """Serialize an SVG ``style`` element holding CSS.

    Args:
        node: The element.
        depth: Its depth.
        ctx: The file context.
        lines: The output lines.

    Raises:
        CleanError: If the CSS is invalid.
    """
    pad = _TAB * depth
    try:
        css = format_css(node.text or "", path=str(ctx.path))
    except CleanError as error:
        reason = str(error).removesuffix(".")
        raise CleanError(_("error.svg-style").format(path=ctx.path, line=node.sourceline, reason=reason)) from error
    lines.append(pad + _start_tag(node, ctx, empty=False))
    lines.extend(pad + _TAB + _escape_text(line) if line else "" for line in css.splitlines())
    lines.append(f"{pad}</{_name(node)}>")


def _write(node: Element, depth: int, ctx: _Context, lines: list[str]) -> None:
    """Serialize a node in block context.

    Args:
        node: The node.
        depth: Its depth.
        ctx: The file context.
        lines: The output lines.
    """
    pad = _TAB * depth
    if not is_element(node):
        lines.append(pad + _special(node))
    elif _is_preserved(node):
        lines.append(pad + _raw(node, ctx))
    elif (
        ctx.svg
        and etree.QName(node).namespace == SVG_NS
        and local_name(node) == "style"
        and len(node) == 0
        and _has_text(node.text)
    ):
        _write_style(node, depth, ctx, lines)
    elif is_mixed(node):
        lines.append(_inline(node, depth, ctx))
    elif len(node) == 0:
        lines.append(pad + _start_tag(node, ctx, empty=True))
    else:
        lines.append(pad + _start_tag(node, ctx, empty=False))
        for kid in node:
            _write(kid, depth + 1, ctx, lines)
        lines.append(f"{pad}</{_name(node)}>")


def _doctype(tree: ElementTree) -> str | None:
    """Build the doctype line from its identifiers, without internal subset.

    Args:
        tree: The parsed tree.

    Returns:
        The doctype, or None if it has no identifier.
    """

    def quoted(value: str) -> str:
        return f"'{value}'" if '"' in value else f'"{value}"'

    info = tree.docinfo
    system = str(info.system_url or "")  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownArgumentType]
    if info.public_id:
        return f"<!DOCTYPE {info.root_name} PUBLIC {quoted(info.public_id)} {quoted(system)}>"
    if system:
        return f"<!DOCTYPE {info.root_name} SYSTEM {quoted(system)}>"
    return None


def format_tree(tree: ElementTree, *, path: PurePath) -> str:
    """Serialize a parsed, normalized markup tree.

    Args:
        tree: The tree from ``parse_markup``, normalized by ``normalize_tree``.
        path: The file path; the suffix (any case) selects the XHTML or SVG specifics.

    Returns:
        The Formatted_Output: XML declaration, one node per line (mixed content on one line), one final LF.

    Raises:
        CleanError: If the tree cannot be formatted.
    """
    suffix = path.suffix.lower()
    ctx = _Context(path, xhtml=suffix == ".xhtml", svg=suffix == ".svg")
    root = tree.getroot()
    lines = ['<?xml version="1.0" encoding="utf-8"?>']
    if not ctx.xhtml and (doctype := _doctype(tree)):
        lines.append(doctype)
    lines += [_special(node) for node in reversed(list(root.itersiblings(preceding=True)))]
    _write(root, 0, ctx, lines)
    lines += [_special(node) for node in root.itersiblings()]
    return "\n".join(lines) + "\n"
