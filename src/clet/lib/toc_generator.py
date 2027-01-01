# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Generation of the table of contents and landmarks for the ``build-toc`` command.

Notes:
-----
Adapted from ``se/se_epub_generate_toc.py`` of the Standard Ebooks tools. Strings that upstream hard-codes in
English follow the book language (``data/templates/strings``), and the colon before a subtitle gets a no-break
space in French.

This module reads the sources (package file, Toc_File, Spine_Files), turns headings into Toc_Items, writes the
text of one entry, computes levels, nests the entries, picks the landmarks and splices both lists into the Toc_File.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, NamedTuple
from urllib.parse import unquote

from lxml import etree

from clet.errors import BuildError
from clet.i18n import translator
from clet.lib.language import primary_subtag
from clet.lib.markup import XML_WS, encode_href, epub_types, xhtml_body
from clet.lib.markup_writer import format_tree
from clet.lib.opf_project import DC_NS, OPF_NS, Built, plan_output, read_tree
from clet.lib.semantics.matching import ROMAN
from clet.lib.spine_generator import matter
from clet.lib.title_generator import book_strings, separator, text_of, title_elements, without_notes
from clet.lib.xml_io import OPS_NS, XHTML_NS, XML_LANG, XML_WHITESPACE, is_element, local_name

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from clet.lib.opf_project import Project
    from clet.lib.xml_io import Element, ElementTree

_ = translator(__name__)

_EPUB_TYPE = f"{{{OPS_NS}}}type"
_SECTIONS = {"section", "article"}
_HEADING = re.compile(r"h[1-6]|hgroup")
_DIVISIONS = {"part", "division", "volume"}
_ORDINAL_PARTS = {"se:label", "z3998:ordinal"}
_MATTERS = {"frontmatter", "bodymatter", "backmatter"}
_BACK_LANDMARKS = {"loi", "endnotes", "bibliography", "glossary", "index"}
_LANDMARK_START = {"section", "article", "nav"}


class SpineFile(NamedTuple):
    """A Spine_File read and parsed.

    Attributes:
        path: The file.
        root: The root element of the parsed file.
    """

    path: Path
    root: Element


class Sources(NamedTuple):
    """What the ToC is built from.

    Attributes:
        language: The primary subtag of the first ``dc:language``.
        toc_path: The Toc_File.
        toc_tree: The parsed Toc_File.
        toc_raw: The bytes of the Toc_File as read.
        files: The Spine_Files in spine order, without the Toc_File.
    """

    language: str
    toc_path: Path
    toc_tree: ElementTree
    toc_raw: bytes
    files: list[SpineFile]


@dataclass
class TocItem:
    """One entry of the table of contents, before nesting.

    Attributes:
        path: The Spine_File of the item.
        href: The ``href`` of the entry, relative to the Toc_File.
        anchor_id: The ``id`` of the nearest ancestor Section_Element that has one, or an empty string.
        title: The title as a detached inline fragment.
        subtitle: The subtitle as a detached inline fragment, if any.
        roman: The Roman numeral text, or an empty string.
        ordinal: Whether the title is an ordinal.
        hidden: Whether the heading, or an examined child, has a ``hidden`` attribute.
        lang: The language of the subtitle or title (``xml:lang``), or an empty string.
        base: The base level (Section_Element ancestors, at least 1).
        level: The level; starts as ``base`` and is adjusted when the levels are computed.
        parent: The ``data-parent`` value of the first element of the file that has one, or an empty string.
        first: Whether the item is the first of its file.
        headingless: Whether the file has no Heading_Element.
        division: Whether the root-most section (or ``body``) is a part, division or volume.
        matter: ``front``, ``body`` or ``back``.
    """

    path: Path
    href: str = ""
    anchor_id: str = ""
    title: Element = field(default_factory=lambda: etree.Element("fragment"))
    subtitle: Element | None = None
    roman: str = ""
    ordinal: bool = False
    hidden: bool = False
    lang: str = ""
    base: int = 1
    level: int = 1
    parent: str = ""
    first: bool = True
    headingless: bool = False
    division: bool = False
    matter: str = "body"


def _sources(project: Project) -> Sources:
    """Read the package file's language, the Toc_File and the Spine_Files.

    Args:
        project: The loaded project.

    Returns:
        The sources.

    Raises:
        BuildError: If the language, spine, an item, a file or the Toc_File is missing or unusable.
    """
    package = project.package
    language = next((t for e in package.iter(f"{{{DC_NS}}}language") if (t := (e.text or "").strip())), "")
    if not language:
        raise BuildError(_("error.no-language"))
    spine = package.find(f"{{{OPF_NS}}}spine")
    if spine is None:
        raise BuildError(_("error.no-spine"))
    items: dict[str, Element] = {}
    for item in package.iter(f"{{{OPF_NS}}}item"):
        items.setdefault(item.get("id", ""), item)
    nav = next((i for i in items.values() if "nav" in XML_WS.split(i.get("properties", ""))), None)
    if nav is None:
        raise BuildError(_("error.no-nav-item"))
    base = project.content_dir
    toc_path = base / unquote(nav.get("href", ""))
    try:
        toc_tree, toc_raw = read_tree(toc_path)
    except BuildError as error:
        raise BuildError(_("error.toc-file").format(path=toc_path, reason=error)) from error
    body = xhtml_body(toc_tree.getroot())
    if body is None or sum(1 for _nav in body.iter(f"{{{XHTML_NS}}}nav")) < 2:
        raise BuildError(_("error.toc-nav").format(path=toc_path))
    files: list[SpineFile] = []
    for itemref in spine.iter(f"{{{OPF_NS}}}itemref"):
        idref = itemref.get("idref", "")
        if (item := items.get(idref)) is None:
            raise BuildError(_("error.no-item").format(idref=idref))
        path = base / unquote(item.get("href", ""))
        if path == toc_path:
            continue
        if not path.is_file():
            raise BuildError(_("error.spine-file-missing").format(path=path))
        root = read_tree(path)[0].getroot()
        if xhtml_body(root) is None:
            raise BuildError(_("error.no-body").format(path=path))
        files.append(SpineFile(path, root))
    return Sources(primary_subtag(language), toc_path, toc_tree, toc_raw, files)


def _replace_by_text(node: Element, text: str) -> None:
    """Replace an element, tail kept, by text."""
    parent = node.getparent()
    if parent is None:
        return
    text += node.tail or ""
    previous = node.getprevious()
    if previous is None:
        parent.text = (parent.text or "") + text
    else:
        previous.tail = (previous.tail or "") + text
    parent.remove(node)


def _empty(fragment: Element) -> bool:
    """Tell whether a fragment has no child and no text."""
    return len(fragment) == 0 and not (fragment.text or "").strip()


def _fragment(node: Element, *, ordinal: bool = False) -> Element:
    """Copy the content of an element as a detached inline fragment.

    Args:
        node: The element.
        ordinal: Whether to replace ``se:label`` and ``z3998:ordinal`` spans by their text and to drop the
            ``z3998:ordinal`` token of the other ``epub:type`` attributes.

    Returns:
        A ``fragment`` element without ``noteref`` links and ``br`` elements, runs of XML_Whitespace reduced to
        one space, and trimmed.
    """
    work = without_notes(node)
    for br in list(work.iterdescendants(f"{{{XHTML_NS}}}br")):
        _replace_by_text(br, " ")
    if ordinal:
        for part in [d for d in work.iterdescendants() if is_element(d)]:
            if part.getparent() is None:
                continue  # inside a span replaced before
            types = epub_types(part)
            if local_name(part) == "span" and set(types) & _ORDINAL_PARTS:
                _replace_by_text(part, text_of(part))
            elif "z3998:ordinal" in types:
                kept = [t for t in types if t != "z3998:ordinal"]
                if kept:
                    part.set(_EPUB_TYPE, " ".join(kept))
                else:
                    del part.attrib[_EPUB_TYPE]
    fragment = etree.Element("fragment")
    fragment.text = work.text
    fragment.extend(list(work))
    for part in fragment.iter():
        if part.text:
            part.text = XML_WS.sub(" ", part.text)
        if part is not fragment and part.tail:
            part.tail = XML_WS.sub(" ", part.tail)
    if len(fragment) == 0:
        fragment.text = (fragment.text or "").strip(XML_WHITESPACE) or None
    else:
        fragment.text = (fragment.text or "").lstrip(XML_WHITESPACE) or None
        fragment[-1].tail = (fragment[-1].tail or "").rstrip(XML_WHITESPACE) or None
    return fragment


def _roman_fragment(numeral: str) -> Element:
    """Return a fragment holding a ``span`` with the Epub_Type ``z3998:roman`` around a numeral."""
    fragment = etree.Element("fragment")
    span = etree.SubElement(fragment, f"{{{XHTML_NS}}}span", {_EPUB_TYPE: "z3998:roman"})
    span.text = numeral
    return fragment


def _set_roman(node: Element, item: TocItem, path: Path) -> None:
    """Take the content of an element as the Roman numeral of an item.

    Args:
        node: The element.
        item: The item to update; its title becomes the numeral span unless already set.
        path: The file, for error messages.

    Raises:
        BuildError: If the text is not a valid Roman_Numeral.
    """
    numeral = text_of(_fragment(node))
    if not ROMAN.fullmatch(numeral):
        raise BuildError(_("error.invalid-roman").format(path=path, text=numeral))
    item.roman = numeral
    if _empty(item.title):
        item.title = _roman_fragment(numeral)


def _subtitle(child: Element, item: TocItem) -> None:
    """Take an examined child as the subtitle (and its language when the title is a numeral or ordinal)."""
    fragment = _fragment(child)
    if item.subtitle is None and not _empty(fragment):
        item.subtitle = fragment
        if (item.roman or item.ordinal) and (lang := child.get(XML_LANG)):
            item.lang = lang


def _is_ordinal_label(node: Element) -> bool:
    """Tell whether an element contains both a ``se:label`` and a ``z3998:ordinal`` part."""
    tokens = {t for d in node.iter() if is_element(d) for t in epub_types(d)}
    return tokens >= _ORDINAL_PARTS


def _examine(child: Element, item: TocItem, path: Path) -> None:
    """Update an item from one child of a heading group (or from the heading itself).

    Args:
        child: The child element.
        item: The item to update.
        path: The file, for error messages.

    Raises:
        BuildError: If a Roman numeral is invalid.
    """
    types = epub_types(child)
    if child.get("hidden") is not None:
        item.hidden = True
    unset = _empty(item.title)
    if "subtitle" in types:
        _subtitle(child, item)
    elif "z3998:roman" in types:
        _set_roman(child, item, path)
    elif "z3998:ordinal" in types:
        if unset:
            item.title, item.ordinal = _fragment(child), True
    elif "title" in types:
        if unset and not item.roman and not item.ordinal:
            item.title = _fragment(child)
            item.lang = item.lang or child.get(XML_LANG, "")
        else:
            _subtitle(child, item)
    elif not types and _is_ordinal_label(child):
        if unset:
            item.title, item.ordinal = _fragment(child, ordinal=True), True
    elif unset:  # ponytail: an untyped child is taken as the title, which the requirements leave open
        item.title = _fragment(child)


def _heading(node: Element, item: TocItem, path: Path) -> None:
    """Fill the title, subtitle, numeral, ordinal mark, language and hidden flag of an item from a heading.

    Args:
        node: A Heading_Element (``h1`` to ``h6`` or ``hgroup``).
        item: The item to fill.
        path: The file, for error messages.

    Raises:
        BuildError: If a Roman numeral is invalid or the title is empty.
    """
    types = epub_types(node)
    if node.get("hidden") is not None:
        item.hidden = True
    if "z3998:roman" in types:
        _set_roman(node, item, path)
    elif "z3998:ordinal" in types:
        item.title, item.ordinal = _fragment(node), True
    elif "title" in types and "fulltitle" not in types:
        item.title = _fragment(node)
    else:
        children = (
            [c for c in node if is_element(c) and (local_name(c) == "p" or _HEADING.fullmatch(local_name(c)))]
            if local_name(node) == "hgroup"
            else [node]
        )
        for child in children:
            _examine(child, item, path)
            if not _empty(item.title) and item.subtitle is not None:
                break
    if _empty(item.title):
        raise BuildError(_("error.no-title").format(path=path))


def _href(path: Path, toc_dir: Path, anchor: str) -> str:
    """Build the ``href`` of an entry, relative to the Toc_File directory, each segment percent-encoded."""
    relative = path.relative_to(toc_dir, walk_up=True).as_posix()
    href = "/".join(encode_href(segment) for segment in relative.split("/"))
    return f"{href}#{encode_href(anchor)}" if anchor else href


def _file_items(source: SpineFile, *, toc_dir: Path, single_body: bool) -> list[TocItem]:
    """Create the Toc_Items of one Spine_File.

    Args:
        source: The file.
        toc_dir: The directory of the Toc_File.
        single_body: Whether the book has exactly one body matter file.

    Returns:
        The items, in document order.

    Raises:
        BuildError: If the file has neither heading nor usable content or title, or a heading is unusable.
    """
    path, root = source
    body = xhtml_body(root)
    if body is None:  # checked by _sources
        raise BuildError(_("error.no-body").format(path=path))
    parent = next((e.get("data-parent", "") for e in root.iter() if is_element(e) and "data-parent" in e.attrib), "")
    kind = matter(root)
    headings = [
        h
        for h in body.iter()
        if is_element(h)
        and _HEADING.fullmatch(local_name(h))
        and not any(local_name(a) == "hgroup" for a in h.iterancestors())
    ]
    if not headings:
        if not any(is_element(e) and local_name(e) in {"p", "header", "img"} for e in body.iter()):
            raise BuildError(_("error.no-content").format(path=path))
        title = next((t for t in title_elements(root) if (t.text or "").strip()), None)
        if title is None:
            raise BuildError(_("error.no-title").format(path=path))
        item = TocItem(path, href=_href(path, toc_dir, ""), parent=parent, headingless=True, matter=kind)
        item.title = _fragment(title)
        item.division = bool(set(epub_types(body)) & _DIVISIONS)
        return [item]
    items: list[TocItem] = []
    for index, heading in enumerate(headings):
        sections = [a for a in heading.iterancestors() if local_name(a) in _SECTIONS]
        outer = sections[-1] if sections else body
        anchor = next((i for a in sections if (i := a.get("id"))), "")
        shown = anchor if anchor and (index > 0 or single_body) else ""
        item = TocItem(
            path,
            href=_href(path, toc_dir, shown),
            anchor_id=anchor,
            base=max(len(sections), 1),
            level=max(len(sections), 1),
            parent=parent,
            first=index == 0,
            division=bool(set(epub_types(outer)) & _DIVISIONS),
            matter=kind,
        )
        _heading(heading, item, path)
        items.append(item)
    return items


def _has_kind(root: Element, kind: str) -> bool:
    """Tell whether the ``body`` holds a section or article of the given kind at any depth."""
    body = xhtml_body(root)
    return body is not None and any(
        is_element(e) and local_name(e) in _SECTIONS and kind in epub_types(e) for e in body.iter()
    )


def _items(sources: Sources) -> list[TocItem]:
    """Create the Toc_Items of every Spine_File, with the title page and half title titles applied.

    Args:
        sources: The sources.

    Returns:
        The items, in spine order.

    Raises:
        BuildError: If a file cannot give its items.
    """
    toc_dir = sources.toc_path.parent
    bodies = [f for f in sources.files if matter(f.root) == "body"]
    strings = book_strings(sources.language)
    items: list[TocItem] = []
    for source in sources.files:
        file_items = _file_items(source, toc_dir=toc_dir, single_body=len(bodies) == 1)
        if _has_kind(source.root, "titlepage"):
            for item in file_items:
                item.title = _text_fragment(strings["title-titlepage"])
                item.roman, item.ordinal, item.lang = "", False, ""
        items.extend(file_items)
    if len(bodies) == 1 and all(i.headingless for i in items if i.path == bodies[0].path):
        half = {f.path for f in sources.files if _has_kind(f.root, "halftitlepage")}
        for item in items:
            if item.path in half:
                item.title, item.roman = _text_fragment(strings["toc-halftitlepage"]), ""
    return items


def _text_fragment(text: str) -> Element:
    """Return a fragment holding plain text."""
    fragment = etree.Element("fragment")
    fragment.text = text
    return fragment


def _add_text(target: Element, text: str) -> None:
    """Append text after the last child of ``target`` (or in its text when it has none)."""
    if len(target):
        target[-1].tail = (target[-1].tail or "") + text
    else:
        target.text = (target.text or "") + text


def _add_fragment(target: Element, fragment: Element) -> None:
    """Append a copy of the content of a fragment to ``target``."""
    fragment = copy.deepcopy(fragment)
    _add_text(target, fragment.text or "")
    target.extend(list(fragment))


def _entry(item: TocItem, language: str) -> Element:
    """Write the ``a`` element of a Toc_Item.

    Args:
        item: The item.
        language: The primary subtag of the book.

    Returns:
        A detached ``a`` element.
    """
    entry = etree.Element(f"{{{XHTML_NS}}}a", {"href": item.href}, nsmap={None: XHTML_NS})  # pyright: ignore[reportArgumentType]
    subtitle = item.subtitle
    if item.roman and subtitle is None:
        entry.set(_EPUB_TYPE, "z3998:roman")
        entry.text = item.roman
        return entry
    if subtitle is not None and (item.roman or item.hidden or item.ordinal or item.division):
        if item.roman:
            etree.SubElement(entry, f"{{{XHTML_NS}}}span", {_EPUB_TYPE: "z3998:roman"}).text = item.roman
            _add_text(entry, separator(language))
        else:
            _add_fragment(entry, item.title)
            last = text_of(item.title).rstrip()[-1:]
            punctuated = bool(last) and unicodedata.category(last).startswith("P")
            _add_text(entry, " " if punctuated else separator(language))
        target = etree.SubElement(entry, f"{{{XHTML_NS}}}span", {XML_LANG: item.lang}) if item.lang else entry
        _add_fragment(target, subtitle)
        return entry
    _add_fragment(entry, item.title)
    if item.lang:
        entry.set(XML_LANG, item.lang)
    word = book_strings(language)["toc-epigraph"]
    if len(entry) == 0 and (m := re.fullmatch(re.escape(word) + r" ([IVX]+)", entry.text or "")):
        entry.text = f"{word} "
        etree.SubElement(entry, f"{{{XHTML_NS}}}span", {_EPUB_TYPE: "z3998:roman"}).text = m.group(1)
    return entry


def _levels(items: Sequence[TocItem], half_title_files: set[Path]) -> None:
    """Compute the level of every item, in place.

    Args:
        items: The items in spine order.
        half_title_files: The front matter files that hold a ``halftitlepage`` section.
    """
    known: dict[str, int] = {}
    for item in items:
        parent_level = known.get(item.parent) if item.parent else None
        item.level = item.base if parent_level is None else parent_level + item.base
        if item.anchor_id:
            known[item.anchor_id] = item.level
    halves = [index for index, item in enumerate(items) if item.path in half_title_files]
    if not halves:
        return
    for index, item in enumerate(items):
        if item.matter == "body" or (item.matter == "front" and index > halves[-1]):
            item.level += 1


def _nest(entries: Sequence[tuple[int, Element]]) -> Element:
    """Write the entries as nested ``ol`` and ``li`` elements.

    Args:
        entries: The ``(level, a element)`` pairs. A greater level than the previous entry opens one nested
            ``ol``; a smaller level closes as many as the difference, never more than were opened.

    Returns:
        The outer ``ol``.

    Raises:
        BuildError: If there is no entry.
    """
    if not entries:
        raise BuildError(_("error.no-items"))
    outer = etree.Element(f"{{{XHTML_NS}}}ol", nsmap={None: XHTML_NS})  # pyright: ignore[reportArgumentType]
    stack = [outer]
    previous = entries[0][0]
    for level, entry in entries:
        if level > previous:
            stack.append(etree.SubElement(stack[-1][-1], f"{{{XHTML_NS}}}ol"))
        elif level < previous:
            del stack[max(1, len(stack) - (previous - level)) :]
        previous = level
        etree.SubElement(stack[-1], f"{{{XHTML_NS}}}li").append(entry)
    return outer


class Landmark(NamedTuple):
    """One landmark.

    Attributes:
        kind: ``titlepage``, ``bodymatter`` or ``backmatter``.
        epub_type: The Epub_Type without ``frontmatter``, ``bodymatter`` and ``backmatter``.
        path: The Spine_File.
        title: The link text.
    """

    kind: str
    epub_type: str
    path: Path
    title: str


def _landmark(source: SpineFile, *, language: str) -> Landmark | None:
    """Pick the landmark of one Spine_File, if any.

    Args:
        source: The file.
        language: The primary subtag of the book.

    Returns:
        The landmark, or ``None`` when the file is not one.

    Raises:
        BuildError: If the body has no ``section``, ``article`` or ``nav`` child.
    """
    path, root = source
    body = xhtml_body(root)
    first = None
    if body is not None:
        first = next((c for c in body if is_element(c) and local_name(c) in _LANDMARK_START), None)
    if body is None or first is None:
        raise BuildError(_("error.no-landmark-section").format(path=path))
    types = epub_types(first) or epub_types(body)
    if not types or (len(types) == 1 and types[0] in _MATTERS):
        return None
    cleaned = " ".join(t for t in types if t not in _MATTERS)
    if "titlepage" in types:
        return Landmark("titlepage", cleaned, path, book_strings(language)["title-titlepage"])
    if any("bodymatter" in epub_types(e) for e in body.iter() if is_element(e)):
        return Landmark("bodymatter", cleaned, path, "")
    if matter(root) == "back" and _BACK_LANDMARKS & set(types):
        named = next((text for t in title_elements(root) if (text := XML_WS.sub(" ", text_of(t)).strip())), "")
        return Landmark("backmatter", cleaned, path, named or cleaned[:1].upper() + cleaned[1:])
    return None


def _landmarks(sources: Sources) -> list[Landmark]:
    """Pick the landmarks: title pages, the first body matter file, then the back matter files, in spine order.

    Args:
        sources: The sources.

    Returns:
        The landmarks.

    Raises:
        BuildError: If a Spine_File has no section to examine.
    """
    found = [m for f in sources.files if (m := _landmark(f, language=sources.language)) is not None]
    bodies = [m for m in found if m.kind == "bodymatter"][:1]
    return [m for m in found if m.kind == "titlepage"] + bodies + [m for m in found if m.kind == "backmatter"]


def _landmark_list(landmarks: Sequence[Landmark], *, toc_dir: Path, work_title: str) -> Element:
    """Write the landmarks as an ``ol``."""
    outer = etree.Element(f"{{{XHTML_NS}}}ol", nsmap={None: XHTML_NS})  # pyright: ignore[reportArgumentType]
    for landmark in landmarks:
        is_body = landmark.kind == "bodymatter"
        epub_type = {"titlepage": "titlepage", "bodymatter": "bodymatter"}.get(
            landmark.kind, f"backmatter {landmark.epub_type}"
        )
        link = etree.SubElement(
            etree.SubElement(outer, f"{{{XHTML_NS}}}li"),
            f"{{{XHTML_NS}}}a",
            {_EPUB_TYPE: epub_type, "href": _href(landmark.path, toc_dir, "")},
        )
        link.text = work_title if is_body else landmark.title
    return outer


def _work_title(package: Element) -> str:
    """Return the text of the first ``dc:title``, whitespace reduced."""
    return next((XML_WS.sub(" ", e.text or "").strip() for e in package.iter(f"{{{DC_NS}}}title")), "")


def _check_epub_prefix(root: Element, path: Path) -> None:
    """Refuse a ToC file that binds the ``epub`` prefix to a namespace other than OPS.

    Raises:
        BuildError: If the prefix is bound elsewhere, on any element.
    """
    for element in root.iter(etree.Element):
        namespace = element.nsmap.get("epub")
        if namespace is not None and namespace != OPS_NS:
            raise BuildError(_("error.epub-prefix").format(path=path, namespace=namespace))


def _splice_nav(tree: ElementTree, toc: Element, landmarks: Element, *, path: Path) -> None:
    """Replace the ``ol`` children of the first two ``nav`` elements, keep everything else.

    Args:
        tree: The Toc_File tree, changed in place.
        toc: The new table of contents list.
        landmarks: The new landmarks list.
        path: The Toc_File, for messages.

    Raises:
        BuildError: If ``epub`` is bound to another namespace.
    """
    root = tree.getroot()
    _check_epub_prefix(root, path)
    prefixes = sorted({p for e in root.iter(etree.Element) for p in e.nsmap if p})
    body = xhtml_body(root)
    navs = list(body.iter(f"{{{XHTML_NS}}}nav"))[:2] if body is not None else []
    for nav, new in zip(navs, (toc, landmarks), strict=False):
        olds = [c for c in nav if c.tag == f"{{{XHTML_NS}}}ol"]
        if olds:
            new.tail = olds[0].tail
            nav.replace(olds[0], new)
            for old in olds[1:]:
                nav.remove(old)
        else:
            nav.append(new)
    if any(_EPUB_TYPE in e.attrib for e in (*toc.iter(etree.Element), *landmarks.iter(etree.Element))):
        etree.cleanup_namespaces(root, top_nsmap={"epub": OPS_NS}, keep_ns_prefixes=prefixes)


def rebuild_toc(project: Project) -> Built:
    """Regenerate the table of contents and landmarks of a project.

    Args:
        project: The loaded project.

    Returns:
        The complete formatted Toc_File and the planned write (``None`` when unchanged).

    Raises:
        BuildError: If the sources are unusable or ``epub`` is bound to another namespace.
    """
    sources = _sources(project)
    items = _items(sources)
    half = {f.path for f in sources.files if matter(f.root) == "front" and _has_kind(f.root, "halftitlepage")}
    _levels(items, half)
    toc = _nest([(item.level, _entry(item, sources.language)) for item in items])
    picked = _landmarks(sources)
    work_title = _work_title(project.package)
    if not work_title and any(m.kind == "bodymatter" for m in picked):
        raise BuildError(_("error.no-work-title"))
    landmarks = _landmark_list(picked, toc_dir=sources.toc_path.parent, work_title=work_title)
    _splice_nav(sources.toc_tree, toc, landmarks, path=sources.toc_path)
    return Built(
        format_tree(sources.toc_tree, path=sources.toc_path),
        plan_output(sources.toc_path, sources.toc_tree, sources.toc_raw),
    )
