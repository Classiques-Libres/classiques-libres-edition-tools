# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Generation of the OPF ``manifest`` element for the ``build-manifest`` command.

Notes:
-----
Adapted from the Standard Ebooks ``se build-manifest`` command. The manifest lists every content file with its
media type and properties, in natural order of the ``href``.
"""

from __future__ import annotations

import copy
import logging
from typing import TYPE_CHECKING

from lxml import etree

from clet.errors import BuildError
from clet.i18n import translator
from clet.lib.markup import encode_href, epub_types
from clet.lib.opf_project import (
    OPF_NS,
    Built,
    content_files,
    natural_key,
    plan_output,
    read_tree,
    render_element,
    splice,
)
from clet.lib.xml_io import XHTML_NS, is_element

if TYPE_CHECKING:
    from pathlib import Path

    from clet.lib.opf_project import Project
    from clet.lib.xml_io import Element

logger = logging.getLogger(__name__)
_ = translator(__name__)

MATHML_NS = "http://www.w3.org/1998/Math/MathML"

MEDIA_TYPES: dict[str, str] = {
    ".gif": "image/gif",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".ogg": "audio/ogg; codecs=opus",
    ".css": "text/css",
    ".ttf": "application/font-sfnt",
    ".otf": "application/vnd.ms-opentype",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".xhtml": "application/xhtml+xml",
}
SEARCH_KEY_MAP = "application/vnd.epub.search-key-map+xml"
PROPERTY_ORDER = ("cover-image", "glossary", "mathml", "svg", "nav", "search-key-map")


def _is_xhtml(element: Element, name: str) -> bool:
    """Tell whether an element is the XHTML element ``name``."""
    return element.tag == f"{{{XHTML_NS}}}{name}"


def _xhtml_properties(path: Path) -> set[str]:
    """Find the ``glossary``, ``mathml``, ``svg`` and ``nav`` properties of an XHTML file.

    Args:
        path: The XHTML file.

    Returns:
        The properties found.

    Raises:
        BuildError: If the file cannot be read or parsed.
    """
    root = read_tree(path)[0].getroot()
    found = {"mathml"} if MATHML_NS in root.nsmap.values() else set[str]()
    for element in filter(is_element, root.iter()):
        tokens = epub_types(element)
        if "glossary" in tokens and not any(_is_xhtml(e, "nav") for e in (element, *element.iterancestors())):
            found.add("glossary")
        if _is_xhtml(element, "nav") and "toc" in tokens:
            found.add("nav")
        if _is_xhtml(element, "img") and element.get("src", "").endswith(".svg"):
            found.add("svg")
    return found


def _media_type(path: Path) -> tuple[str | None, set[str]]:
    """Find the media type and the content based properties of a file.

    Args:
        path: The content file.

    Returns:
        The media type (``None`` when the file gets no ``item``) and the properties.
    """
    suffix = path.suffix
    if suffix == ".xml":
        root = read_tree(path)[0].getroot()
        if root.tag == "search-key-map":
            return SEARCH_KEY_MAP, {"glossary", "search-key-map"}
        return None, set()
    if suffix == ".xhtml":
        return MEDIA_TYPES[suffix], _xhtml_properties(path)
    return MEDIA_TYPES.get(suffix), set()


def _is_ncname(name: str) -> bool:
    """Tell whether a file name is a valid XML ``NCName``."""
    try:
        etree.QName(name)
    except ValueError:
        return False
    return ":" not in name


def generate_manifest(project: Project) -> Element:
    """Build the ``manifest`` element of a project.

    Args:
        project: The loaded project.

    Returns:
        A new ``manifest`` element with one ``item`` per file that has a media type.

    Raises:
        BuildError: If a file cannot be read or two items share a file name.
    """
    base = project.content_dir
    items: list[tuple[str, dict[str, str]]] = []
    names: dict[str, Path] = {}
    for path in content_files(project):
        media_type, properties = _media_type(path)
        if media_type is None:
            continue
        if path.name in names:
            raise BuildError(_("error.duplicate-name").format(first=names[path.name], second=path))
        names[path.name] = path
        if not _is_ncname(path.name):
            logger.warning(_("warning.invalid-id").format(path=path))
        if path.stem == "cover":
            properties.add("cover-image")
        href = "/".join(encode_href(part) for part in path.relative_to(base).parts)
        attributes = {"href": href, "id": path.name, "media-type": media_type}
        if properties:
            attributes["properties"] = " ".join(p for p in PROPERTY_ORDER if p in properties)
        items.append((href, attributes))
    manifest = etree.Element(f"{{{OPF_NS}}}manifest", nsmap={None: OPF_NS})  # pyright: ignore[reportArgumentType]
    for _href, attributes in sorted(items, key=lambda item: natural_key(item[0])):
        etree.SubElement(manifest, f"{{{OPF_NS}}}item", attributes)
    return manifest


def rebuild_manifest(project: Project) -> Built:
    """Replace or insert the ``manifest`` element of a project.

    Args:
        project: The loaded project.

    Returns:
        The formatted new ``manifest`` element and the planned write of the package file.

    Raises:
        BuildError: If the manifest cannot be generated.
    """
    manifest = generate_manifest(project)
    splice(project.package, "manifest", lambda _old: copy.deepcopy(manifest), after=("metadata",), at_end=False)
    return Built(render_element(manifest), plan_output(project.metadata_path, project.tree, project.raw))


__all__ = ["MEDIA_TYPES", "PROPERTY_ORDER", "generate_manifest", "rebuild_manifest"]
