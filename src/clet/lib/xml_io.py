# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Safe XML parsing and deterministic XML writing."""

from __future__ import annotations

from typing import TYPE_CHECKING

from lxml import etree

if TYPE_CHECKING:
    from pathlib import Path

XML_WHITESPACE = " \t\r\n"
XHTML_NS = "http://www.w3.org/1999/xhtml"
XML_NS = "http://www.w3.org/XML/1998/namespace"
XML_LANG = f"{{{XML_NS}}}lang"
SVG_NS = "http://www.w3.org/2000/svg"
OPS_NS = "http://www.idpf.org/2007/ops"

type Element = etree._Element  # pyright: ignore[reportPrivateUsage]
type ElementTree = etree._ElementTree  # pyright: ignore[reportPrivateUsage]


def is_element(node: Element) -> bool:
    """Tell an element from a comment or processing instruction.

    Args:
        node: The node.

    Returns:
        True for an element.
    """
    return isinstance(node.tag, str)  # pyright: ignore[reportUnnecessaryIsInstance]


def local_name(node: Element) -> str:
    """Return the local name of an element.

    Args:
        node: The node.

    Returns:
        The tag without namespace, or an empty string for a comment or processing instruction.
    """
    return node.tag.rpartition("}")[2] if is_element(node) else ""


def parse_xml(data: bytes) -> Element:
    """Parse XML bytes without resolving entities or touching the network.

    Args:
        data: The XML document as bytes.

    Returns:
        The root element.
    """
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    return etree.fromstring(data, parser)  # nosec B320


def write_xml(path: Path, root: Element) -> None:
    """Write an element tree as UTF-8 XML with a declaration, no BOM and LF only.

    Args:
        path: Destination file.
        root: Root element to serialize.

    Raises:
        ValueError: If the serialized output contains a carriage return.
    """
    data: bytes = etree.tostring(root, xml_declaration=True, encoding="utf-8")
    if b"\r" in data:
        raise ValueError("serialized XML contains a carriage return")
    path.write_bytes(data + b"\n")
