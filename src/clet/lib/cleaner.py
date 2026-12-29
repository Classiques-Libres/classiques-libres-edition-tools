# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Markup cleaning for the ``clean`` command.

Notes:
-----
This module holds the attribute helpers (XML_Whitespace tokenizing, ``class`` and ``epub:type`` sorting, ``href``
percent-encoding), the input preparation, safe parsing and normalization of markup, and its serializer
(``format_markup``).
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass
from html.entities import html5
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

from lxml import etree

from clet.errors import CleanError
from clet.i18n import I18n
from clet.lib.css_formatter import format_css
from clet.lib.xml_io import XHTML_NS

if TYPE_CHECKING:
    from pathlib import PurePath

    from clet.lib.xml_io import Element

t = I18n(__name__, None)
_ = t.gettranslation

_XML_WS = re.compile(r"[ \t\r\n]+")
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
    return [token for token in _XML_WS.split(value) if token]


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


def _encode_href(value: str) -> str:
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


_OPS_TYPE = "{http://www.idpf.org/2007/ops}type"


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
        value = (_nfc(raw) or "").strip(" \t\r\n")
        qname = etree.QName(key)
        local = qname.localname.lower() if lower else qname.localname
        if local == "href":
            value = _encode_href(value)
        if lower:
            key = f"{{{qname.namespace}}}{local}" if qname.namespace else local
        if xhtml and key == _OPS_TYPE:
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


def normalize_tree(tree: etree._ElementTree, path: PurePath) -> None:  # pyright: ignore[reportPrivateUsage]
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
        if not isinstance(node.tag, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            continue  # comment or processing instruction
        _normalize_attributes(node, path, xhtml=xhtml)
        if xhtml and (qname := etree.QName(node)).namespace == XHTML_NS:
            node.tag = f"{{{XHTML_NS}}}{qname.localname.lower()}"


def parse_markup(path: PurePath, text: str) -> etree._ElementTree:  # pyright: ignore[reportPrivateUsage]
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


_TAB = "\t"
_SVG_NS = "http://www.w3.org/2000/svg"
_XML_NS = "http://www.w3.org/XML/1998/namespace"
_COLLAPSE = re.compile(r"[ \t\r\n]+")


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


def _is_element(node: Element) -> bool:
    """Tell an element from a comment or processing instruction.

    Args:
        node: The node.

    Returns:
        True for an element.
    """
    return isinstance(node.tag, str)  # pyright: ignore[reportUnnecessaryIsInstance]


def _local(node: Element) -> str:
    """Return the local name of an element.

    Args:
        node: The node.

    Returns:
        The local name, or an empty string for a comment or processing instruction.
    """
    return etree.QName(node).localname if _is_element(node) else ""


def _name(node: Element) -> str:
    """Return the qualified name of an element.

    Args:
        node: The element.

    Returns:
        ``prefix:local`` or ``local``.
    """
    return f"{node.prefix}:{_local(node)}" if node.prefix else _local(node)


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
    prefixes = {_XML_NS: "xml"}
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
    return bool((value or "").strip(" \t\r\n"))


def _is_preserved(node: Element) -> bool:
    """Tell whether an element is a Preserved_Element.

    Args:
        node: The element.

    Returns:
        True for ``pre`` and for ``xml:space="preserve"``.
    """
    return _local(node) == "pre" or node.get(f"{{{_XML_NS}}}space") == "preserve"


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
    return any(not a.tail or _local(a) == "br" for a, _b in pairwise(kids))


def _raw(node: Element, ctx: _Context) -> str:
    """Serialize a node with its content verbatim.

    Args:
        node: The node.
        ctx: The file context.

    Returns:
        The markup, without the tail.
    """
    if not _is_element(node):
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
    return ["text", _escape_text(_COLLAPSE.sub(" ", value))]


def _flatten(node: Element, ctx: _Context) -> list[list[str]]:
    """Flatten a node into ``[kind, text]`` tokens; kind is ``tag``, ``br`` (ends a br) or ``text``.

    Args:
        node: The node.
        ctx: The file context.

    Returns:
        The tokens, without the tail.
    """
    if not _is_element(node) or _is_preserved(node):
        return [["tag", _raw(node, ctx)]]
    kind = "br" if _local(node) == "br" else "tag"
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
    if not _is_element(node):
        lines.append(pad + _special(node))
    elif _is_preserved(node):
        lines.append(pad + _raw(node, ctx))
    elif (
        ctx.svg
        and etree.QName(node).namespace == _SVG_NS
        and _local(node) == "style"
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


def _doctype(tree: etree._ElementTree) -> str | None:  # pyright: ignore[reportPrivateUsage]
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


def format_markup(text: str, *, path: PurePath) -> str:
    """Format XML or XHTML markup.

    Args:
        text: The file text.
        path: The file path; the suffix (any case) selects the XHTML or SVG specifics.

    Returns:
        The Formatted_Output: XML declaration, one node per line (mixed content on one line), one final LF.

    Raises:
        CleanError: If the markup cannot be parsed or formatted.
    """
    tree = parse_markup(path, text)
    normalize_tree(tree, path)
    return format_tree(tree, path=path)


def format_tree(tree: etree._ElementTree, *, path: PurePath) -> str:  # pyright: ignore[reportPrivateUsage]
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


SUPPORTED_SUFFIXES = frozenset({".xhtml", ".svg", ".opf", ".ncx", ".xml", ".css"})


@dataclass(frozen=True)
class Discovery:
    """The result of target discovery.

    Attributes:
        files: Resolved, unique Supported_Files in ascending order.
        missing: Targets that do not exist, as given.
        skipped: File Targets that are not Supported_Files, as given.
    """

    files: list[Path]
    missing: list[Path]
    skipped: list[Path]


def discover(targets: list[Path], suffixes: frozenset[str] = SUPPORTED_SUFFIXES) -> Discovery:
    """Find the files to clean.

    Args:
        targets: Files and directories given on the command line.
        suffixes: Lower-case suffixes of the files to keep.

    Returns:
        The files to clean, the missing Targets and the unsupported file Targets.
    """
    found: set[Path] = set()
    missing: list[Path] = []
    skipped: list[Path] = []
    for target in targets:
        if not target.exists() and not target.is_symlink():
            missing.append(target)
        elif target.is_dir():
            for root, dirnames, filenames in target.walk():
                dirnames[:] = [name for name in dirnames if not name.startswith(".")]
                found.update((root / name).resolve() for name in filenames if Path(name).suffix.lower() in suffixes)
        elif target.suffix.lower() in suffixes:
            found.add(target.resolve())
        else:
            skipped.append(target)
    return Discovery(sorted(found), missing, skipped)


def read_text(path: Path) -> tuple[str, bytes]:
    """Read a file as strict UTF-8, without newline translation and without a leading BOM.

    Args:
        path: The file.

    Returns:
        The text and the raw bytes.

    Raises:
        CleanError: If the file cannot be read or is not valid UTF-8.
    """
    try:
        data = path.read_bytes()
    except OSError as error:
        raise CleanError(_("error.read").format(path=path, reason=error.strerror or str(error))) from error
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CleanError(_("error.invalid-utf8").format(path=path, offset=error.start)) from error
    return text.removeprefix("\ufeff"), data


def format_text(path: Path, text: str) -> str:
    """Format a file's text according to its suffix.

    Args:
        path: The file path.
        text: The file text.

    Returns:
        The Formatted_Output.

    Raises:
        CleanError: If the text cannot be formatted.
    """
    if path.suffix.lower() == ".css":
        return format_css(text, path=str(path))
    return format_markup(text, path=path)


def replace_file(path: Path, data: bytes) -> None:
    """Replace a file atomically, keeping its permissions.

    Args:
        path: The file.
        data: The new content.

    Raises:
        CleanError: If the file cannot be written.
    """
    # ponytail: a process killed between mkstemp and replace leaves a stray temp file next to the target.
    # Upgrade path: none needed unless that matters; the temp name starts with "." so discovery skips it.
    temp: Path | None = None
    try:
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        temp = Path(name)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        shutil.copymode(path, temp)
        temp.replace(path)
    except OSError as error:
        if temp is not None:
            temp.unlink(missing_ok=True)
        raise CleanError(_("error.write").format(path=path, reason=error.strerror or str(error))) from error
