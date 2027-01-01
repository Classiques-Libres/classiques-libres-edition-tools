# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Generation of the OPF ``spine`` element for the ``build-spine`` command.

Notes:
-----
Adapted from the Standard Ebooks ``se build-spine`` command. The reading order is a best guess from the
semantics of each file: front matter, body matter (following ``data-parent`` chains), then back matter.
"""

from __future__ import annotations

import copy
import logging
from typing import TYPE_CHECKING, Literal

from lxml import etree

from clet.errors import BuildError
from clet.i18n import translator
from clet.lib.markup import epub_types, xhtml_body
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

FRONT_FIRST = (
    "titlepage",
    "dedication",
    "preamble",
    "introduction",
    "foreword",
    "preface",
    "epigraph",
    "z3998:dramatis-personae",
)
BACK_FIRST = ("afterword", "appendix", "glossary", "endnotes", "loi")
BACK_LAST = ("imprint", "colophon", "copyright-page")

_SECTIONS = (f"{{{XHTML_NS}}}section", f"{{{XHTML_NS}}}article")

type _File = tuple[Path, Element]


def matter(root: Element) -> Literal["front", "body", "back"]:
    """Classify a file by the ``epub:type`` of the children of its root.

    Args:
        root: The root element of an XHTML file.

    Returns:
        ``front`` if a child has the token ``frontmatter``, else ``back`` if one has ``backmatter``, else ``body``.
    """
    tokens = {token for child in root if is_element(child) for token in epub_types(child)}
    if "frontmatter" in tokens:
        return "front"
    return "back" if "backmatter" in tokens else "body"


def _has_kind(root: Element, kind: str) -> bool:
    """Tell whether the ``body`` holds a section or article of the given kind at any depth."""
    body = xhtml_body(root)
    return body is not None and any(
        element.tag in _SECTIONS and kind in epub_types(element) for element in body.iter(*_SECTIONS)
    )


def _by_name(files: list[_File]) -> list[_File]:
    """Sort files in Natural_Order of the file name."""
    return sorted(files, key=lambda file: natural_key(file[0].name))


def _pull(files: list[_File], kind: str) -> list[_File]:
    """Remove the files of a kind from a group and return them in Natural_Order of the file name.

    Args:
        files: The group, modified in place.
        kind: The section kind.

    Returns:
        The removed files.
    """
    pulled = [file for file in files if _has_kind(file[1], kind)]
    files[:] = [file for file in files if file not in pulled]
    return _by_name(pulled)


def _first_child(root: Element) -> Element | None:
    """Return the first child element of the ``body``."""
    body = xhtml_body(root)
    return next((child for child in body if is_element(child)), None) if body is not None else None


def _sort_keys(body_files: list[_File]) -> dict[Path, str]:
    """Compute the Sort_Key of each body matter file.

    Args:
        body_files: The body matter files.

    Returns:
        The Sort_Key by path.

    Raises:
        BuildError: If a ``data-parent`` chain repeats an ``id``.
    """
    attributes = {
        path: (c.get("id"), c.get("data-parent")) if (c := _first_child(root)) is not None else (None, None)
        for path, root in body_files
    }
    parents = {i: p for i, p in attributes.values() if i is not None}
    keys: dict[Path, str] = {}
    for path, _root in body_files:
        own, parent = attributes[path]
        if own is None or parent is None:
            keys[path] = path.name
            continue
        chain = [own]
        current: str | None = parent
        while current is not None:
            if current in chain:
                raise BuildError(_("error.parent-cycle").format(path=path, id=current))
            chain.append(current)
            current = parents.get(current)
        keys[path] = "/".join(reversed(chain))
    return keys


def generate_spine(project: Project) -> Element:
    """Build the ``spine`` element of a project.

    Args:
        project: The loaded project.

    Returns:
        A new ``spine`` element with one ``itemref`` per considered file.

    Raises:
        BuildError: If a file cannot be read, two files share a name, or a ``data-parent`` chain loops.
    """
    groups: dict[str, list[_File]] = {"front": [], "body": [], "back": []}
    names: dict[str, Path] = {}
    for path in content_files(project):
        if path.suffix != ".xhtml":
            continue
        root = read_tree(path)[0].getroot()
        body = xhtml_body(root)
        if body is not None and any(
            e.tag == f"{{{XHTML_NS}}}nav" and "toc" in epub_types(e) for e in body.iter(f"{{{XHTML_NS}}}nav")
        ):
            continue
        if path.name in names:
            raise BuildError(_("error.duplicate-name").format(first=names[path.name], second=path))
        names[path.name] = path
        groups[matter(root)].append((path, root))

    front = groups["front"]
    ordered = [f for kind in FRONT_FIRST for f in _pull(front, kind)]
    last = _pull(front, "halftitlepage")
    ordered += _by_name(front) + last

    body_files = groups["body"]
    ordered += _pull(body_files, "prologue")
    keys = _sort_keys(body_files)
    ordered += sorted(body_files, key=lambda f: (natural_key(keys[f[0]]), natural_key(f[0].name)))

    back = groups["back"]
    ordered += [f for kind in BACK_FIRST for f in _pull(back, kind)]
    last = [f for kind in BACK_LAST for f in _pull(back, kind)]
    ordered += _by_name(back) + last

    spine = etree.Element(f"{{{OPF_NS}}}spine", nsmap={None: OPF_NS})  # pyright: ignore[reportArgumentType]
    for path, _root in ordered:
        etree.SubElement(spine, f"{{{OPF_NS}}}itemref", {"idref": path.name})
    return spine


def _merged(generated: Element, old: Element | None) -> Element:
    """Copy the generated spine, carrying over the attributes of the old ``spine`` and its ``itemref`` elements.

    Args:
        generated: The generated ``spine``.
        old: The element being replaced, or ``None`` when inserting.

    Returns:
        The new ``spine`` element.
    """
    new = copy.deepcopy(generated)
    if old is None:
        return new
    for name, value in old.attrib.items():
        new.set(str(name), str(value))
    extra: dict[str, dict[str, str]] = {}
    for itemref in old.iter(f"{{{OPF_NS}}}itemref"):
        extra.setdefault(itemref.get("idref", ""), {str(k): str(v) for k, v in itemref.attrib.items()})
    for itemref in new:
        for name, value in extra.get(itemref.get("idref", ""), {}).items():
            if name != "idref":
                itemref.set(name, value)
    return new


def rebuild_spine(project: Project) -> Built:
    """Replace or insert the ``spine`` element of a project.

    Args:
        project: The loaded project.

    Returns:
        The formatted new ``spine`` element and the planned write of the package file.

    Raises:
        BuildError: If the spine cannot be generated.
    """
    spine = generate_spine(project)
    splice(
        project.package,
        "spine",
        lambda old: _merged(spine, old),
        after=("manifest", "metadata"),
        at_end=True,
    )
    return Built(render_element(spine), plan_output(project.metadata_path, project.tree, project.raw))


__all__ = ["BACK_FIRST", "BACK_LAST", "FRONT_FIRST", "generate_spine", "matter", "rebuild_spine"]
