# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Build a draft project: import, then build in a temporary directory and move into place."""

from __future__ import annotations

import logging
import shutil
import tempfile
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING

from clet.errors import CletError, ReportedError
from clet.i18n import I18n
from clet.lib import http_client, templates
from clet.lib.importers.importer_registry import Fetch, import_source
from clet.lib.slug import author_slug, slugify
from clet.lib.strings import load_strings
from clet.lib.xml_io import XHTML_NS, write_xml

if TYPE_CHECKING:
    from clet.lib.draft_request import DraftRequest
    from clet.lib.xml_io import Element

logger = logging.getLogger(__name__)
t = I18n(__name__, None)
_ = t.gettranslation

_TEMPLATES = resources.files("clet") / "data" / "templates"
_MIMETYPE = b"application/epub+zip"


def build_draft(request: DraftRequest, fetch: Fetch = http_client.fetch) -> Path:
    """Create a draft project directory atomically.

    The source (if any) is imported first, so import failures touch nothing.
    The tree is then built in a temporary sibling directory and renamed into
    place. With ``force``, an existing project is renamed aside first and
    deleted only once the new one is in place (restored if the move fails).

    Args:
        request: The validated request.
        fetch: Callable downloading a URL, injectable for tests.

    Returns:
        The path of the new project directory.

    Raises:
        ReportedError: If author or title is still missing after the import (already logged).
        CletError: If the project exists without ``force`` or any file operation fails.
    """
    source_url = request.source[1] if request.source else None
    authors, title = request.authors, request.title
    body: list[Element] = []
    if source_url:
        result = import_source(source_url, request.language, fetch)
        source_url, body = result.source_url, result.body
        if not authors and result.author:
            authors = (result.author,)
        title = title or result.title
    missing = [o for o, v in (("--author", authors), ("--title", title)) if not v]
    if missing or title is None:
        for option in missing:
            logger.error(_("error.missing-after-import").format(option=option))
        raise ReportedError(_("error.missing-after-import-summary"))

    output_dir = request.output_dir
    project_dir = output_dir / f"{author_slug(authors)}_{slugify(title)}"
    exists = project_dir.exists() or project_dir.is_symlink()
    if exists and not request.force:
        raise CletError(_("error.exists").format(path=project_dir))

    try:
        tmp = Path(tempfile.mkdtemp(prefix=".clet-", dir=output_dir))
    except OSError as e:
        raise CletError(_("error.output-dir").format(path=e.filename or output_dir, reason=e.strerror or e)) from e
    try:
        try:
            _write_tree(tmp, request, authors, title, source_url, body)
        except OSError as e:
            raise CletError(_("error.write-failed").format(path=e.filename or tmp, reason=e.strerror or e)) from e
        _move_into_place(tmp, project_dir, exists=exists)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return project_dir


def _move_into_place(tmp: Path, project_dir: Path, *, exists: bool) -> None:
    """Rename ``tmp`` to ``project_dir``, keeping any old project until the new one is in place."""
    if not exists:
        tmp.rename(project_dir)
        return
    old = tmp.with_name(tmp.name + ".old")
    project_dir.rename(old)
    try:
        tmp.rename(project_dir)
    except BaseException:
        old.rename(project_dir)
        raise
    if old.is_dir() and not old.is_symlink():
        shutil.rmtree(old, ignore_errors=True)
    else:
        old.unlink(missing_ok=True)


def _write_tree(
    root: Path,
    request: DraftRequest,
    authors: tuple[str, ...],
    title: str,
    source_url: str | None,
    body: list[Element],
) -> None:
    """Write the whole project skeleton under ``root``."""
    lang = request.language
    strings = load_strings(lang)
    epub = root / "src" / "epub"
    for d in (epub / "css", epub / "images", epub / "text", root / "src" / "META-INF"):
        d.mkdir(parents=True)

    (root / "mimetype").write_bytes(_MIMETYPE)
    for name, dest in (("core.css", epub / "css"), ("logo.svg", epub / "images")):
        (dest / name).write_bytes((_TEMPLATES / name).read_bytes())
    write_xml(
        root / "src" / "META-INF" / "container.xml",
        templates.fill_template("container.xml", {}, strings, lang),
    )

    joined = ", ".join(authors)
    common = {"TITLE": title, "AUTHOR": joined}
    people = {"TRANSLATOR": request.translator, "ILLUSTRATOR": request.illustrator}
    write_xml(
        epub / "content.opf",
        templates.fill_content_opf(
            authors=authors,
            title=title,
            license_=request.license_,
            source_url=source_url,
            strings=strings,
            language_tag=lang,
            translator=request.translator,
            illustrator=request.illustrator,
        ),
    )
    write_xml(epub / "toc.xhtml", templates.fill_template("toc.xhtml", common, strings, lang))
    text = epub / "text"
    write_xml(text / "titlepage.xhtml", templates.fill_template("titlepage.xhtml", common | people, strings, lang))
    write_xml(
        text / "colophon.xhtml",
        templates.fill_colophon(
            title=title,
            authors=authors,
            email=request.email,
            translator=request.translator,
            illustrator=request.illustrator,
            source_url=source_url,
            strings=strings,
            language_tag=lang,
        ),
    )
    write_xml(text / "imprint.xhtml", templates.fill_template("imprint.xhtml", {}, strings, lang))
    write_xml(
        text / "uncopyright.xhtml",
        templates.fill_uncopyright(
            license_=request.license_, source_url=source_url, strings=strings, language_tag=lang
        ),
    )
    # Req 6.1 open point: the stub (with its title heading, needed by build-toc) is kept without source.
    body_root = templates.fill_template("body.xhtml", {"TITLE": title}, strings, lang)
    if body:
        section = body_root.find(f".//{{{XHTML_NS}}}section")
        if section is not None:
            section.extend(body)
    write_xml(text / "body.xhtml", body_root)
