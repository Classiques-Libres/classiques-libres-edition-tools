# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Shared plumbing of the ``build-manifest``, ``build-spine`` and ``build-toc`` commands.

Notes:
-----
Adapted from the project handling of the Standard Ebooks ``se build-*`` commands. This module loads a project
(container file, package file), lists its content files, runs a build per directory and splices generated
elements into the package tree.
"""

from __future__ import annotations

import copy
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from lxml import etree

from clet.errors import BuildError, CleanError, ReportedError
from clet.i18n import translator
from clet.lib.batch import Output
from clet.lib.files import read_text
from clet.lib.markup import normalize_tree, parse_markup
from clet.lib.markup_writer import format_tree

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from clet.lib.xml_io import Element, ElementTree

logger = logging.getLogger(__name__)
_ = translator(__name__)

OPF_NS = "http://www.idpf.org/2007/opf"
DC_NS = "http://purl.org/dc/elements/1.1/"
CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"

_DIGITS = re.compile(r"(\d+)")


class Built(NamedTuple):
    """What a build returns for one directory.

    Attributes:
        shown: The text printed by ``-s``.
        output: The planned write, or ``None`` when the file is already up to date.
    """

    shown: str
    output: Output | None


@dataclass(frozen=True)
class Project:
    """A loaded ebook project.

    Attributes:
        directory: The project directory.
        metadata_path: The package file.
        tree: The parsed package file.
        raw: The bytes of the package file as read.
    """

    directory: Path
    metadata_path: Path
    tree: ElementTree
    raw: bytes

    @property
    def package(self) -> Element:
        """The root ``package`` element."""
        return self.tree.getroot()

    @property
    def content_dir(self) -> Path:
        """The directory holding the package file."""
        return self.metadata_path.parent


def natural_key(value: str) -> tuple[tuple[int | str, ...], str]:
    """Return a sort key that compares digit runs as integers.

    Args:
        value: The string to sort.

    Returns:
        The runs (text, integer, text, ...) and the string itself as a tie-break (``01`` and ``1``). The string
        is kept apart from the runs so that it is never compared with an integer run.
    """
    return tuple(int(p) if i % 2 else p for i, p in enumerate(_DIGITS.split(value))), value


def read_tree(path: Path) -> tuple[ElementTree, bytes]:
    """Read, parse and normalize a markup file.

    Args:
        path: The file.

    Returns:
        The normalized tree and the raw bytes.

    Raises:
        BuildError: If the file cannot be read, is not valid UTF-8 or is not well-formed.
    """
    text, data = read_text(path, error=BuildError)
    try:
        tree = parse_markup(path, text)
        normalize_tree(tree, path)
    except CleanError as error:
        raise BuildError(str(error)) from error
    return tree, data


def load_project(directory: Path) -> Project:
    """Load the package file of a project through its container file.

    Args:
        directory: The project directory.

    Returns:
        The loaded project.

    Raises:
        BuildError: If the container or package file is missing, unreadable, malformed or inconsistent.
    """
    src = directory / "src"
    container = src / "META-INF" / "container.xml"
    root = read_tree(container)[0].getroot()
    rootfile = next(root.iter(f"{{{CONTAINER_NS}}}rootfile"), None)
    full_path = (rootfile.get("full-path") or "").strip() if rootfile is not None else ""
    if not full_path:
        raise BuildError(_("error.container-rootfile").format(path=container))
    metadata_path = src / full_path
    if not metadata_path.resolve().is_relative_to(src.resolve()):
        raise BuildError(_("error.container-path").format(path=container))
    tree, raw = read_tree(metadata_path)
    if tree.getroot().tag != f"{{{OPF_NS}}}package":
        raise BuildError(_("error.package-root").format(path=metadata_path))
    return Project(directory, metadata_path, tree, raw)


def content_files(project: Project) -> list[Path]:
    """List the content files of a project.

    Args:
        project: The project.

    Returns:
        Every file under the content directory, at any depth, except the package file, dot files and files in
        dot directories, sorted by relative POSIX path.
    """
    base = project.content_dir
    found: list[Path] = []
    for root, dirnames, filenames in base.walk():
        dirnames[:] = [name for name in dirnames if not name.startswith(".")]
        found.extend(
            root / name for name in filenames if not name.startswith(".") and root / name != project.metadata_path
        )
    return sorted(found, key=lambda path: path.relative_to(base).as_posix())


def process_projects(directories: Sequence[Path], build: Callable[[Project], Built], *, debug: str) -> list[Built]:
    """Run a build for each project directory.

    Args:
        directories: The directories as given on the command line.
        build: The build to run on each loaded project.
        debug: The debug message logged before each directory, with a ``{path}`` placeholder.

    Returns:
        The results, in the order of the directories without duplicates.

    Raises:
        ReportedError: If a directory does not exist (each one is logged first, before anything is read).
        BuildError: From the first directory that fails to load or build.
    """
    missing = [path for path in directories if not path.is_dir()]
    for path in missing:
        logger.error(_("error.directory-missing").format(path=path))
    if missing:
        raise ReportedError
    seen: set[Path] = set()
    results: list[Built] = []
    for path in directories:
        if (key := path.resolve()) in seen:
            continue
        seen.add(key)
        logger.debug(debug.format(path=path))
        results.append(build(load_project(path)))
    return results


def plan_output(path: Path, tree: ElementTree, old: bytes) -> Output | None:
    """Format a tree and plan its write.

    Args:
        path: The file the tree belongs to.
        tree: The tree to write.
        old: The bytes of the file before the run.

    Returns:
        The planned write, or ``None`` when the formatted file equals ``old``.
    """
    data = format_tree(tree, path=path).encode("utf-8")
    return None if data == old else Output(path, data, old)


def splice(
    package: Element,
    name: str,
    make: Callable[[Element | None], Element],
    *,
    after: tuple[str, ...],
    at_end: bool,
) -> None:
    """Replace the children of ``package`` called ``name``, or insert one if there are none.

    Args:
        package: The ``package`` element.
        name: The local name of the OPF child to replace.
        make: Builds the new element from the old one (``None`` when inserting).
        after: Local names of the OPF children to insert after; the first name with a child wins.
        at_end: Where to insert when no ``after`` child exists: at the end, else at the start.
    """
    tag = f"{{{OPF_NS}}}{name}"
    if olds := [child for child in package if child.tag == tag]:
        for old in olds:
            new = make(old)
            new.tail = old.tail
            package.replace(old, new)
        return
    new = make(None)
    for anchor in after:
        if (found := next((c for c in package if c.tag == f"{{{OPF_NS}}}{anchor}"), None)) is not None:
            found.addnext(new)
            return
    if at_end:
        package.append(new)
    else:
        package.insert(0, new)


def render_element(element: Element) -> str:
    """Format one element as ``-s`` prints it.

    Args:
        element: The element.

    Returns:
        The formatted element without the XML declaration, with exactly one final LF.
    """
    text = format_tree(etree.ElementTree(copy.deepcopy(element)), path=Path("element.opf"))
    return text.partition("\n")[2].rstrip("\n") + "\n"


__all__ = [
    "CONTAINER_NS",
    "DC_NS",
    "OPF_NS",
    "Built",
    "Project",
    "content_files",
    "load_project",
    "natural_key",
    "plan_output",
    "process_projects",
    "read_tree",
    "render_element",
    "splice",
]
