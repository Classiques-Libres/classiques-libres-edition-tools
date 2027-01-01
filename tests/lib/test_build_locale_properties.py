# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Property tests: the generated text does not depend on the CLI locale."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from helpers import make, make_project
from hypothesis import given, settings
from hypothesis import strategies as st

from clet import i18n
from clet.lib.manifest_generator import rebuild_manifest
from clet.lib.opf_project import content_files, load_project, read_tree
from clet.lib.spine_generator import rebuild_spine
from clet.lib.title_generator import generate_title
from clet.lib.toc_generator import rebuild_toc

_XHTML_NS = "http://www.w3.org/1999/xhtml"
_EPUB_NS = "http://www.idpf.org/2007/ops"
_KINDS = ("titlepage", "halftitlepage", "epigraph", "dedication", "foreword", "preface", "chapter", "appendix", "loi")
_MATTER = ("frontmatter", "bodymatter", "backmatter")


def _file(kind: str, matter: str, heading: str) -> str:
    """Write one XHTML file: a section of the given type, with a heading when ``heading`` is not empty."""
    title = f"<h2>{heading}</h2>" if heading else ""
    return (
        f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><head><title>x</title></head>'
        f'<body epub:type="{matter}"><section epub:type="{kind}">{title}<p>Texte.</p></section></body></html>'
    )


_files = st.lists(
    st.tuples(st.sampled_from(_KINDS), st.sampled_from(_MATTER), st.sampled_from(["", "Un", "II", "Le Titre"])),
    min_size=1,
    max_size=6,
)


def _generate(directory: Path) -> list[str]:
    """Return every generated text of a project: the titles, the manifest, the spine and the ToC."""
    project = load_project(directory)
    titles = [generate_title(read_tree(p)[0].getroot(), path=p) for p in content_files(project)]
    return [*titles, *(b.shown for b in (rebuild_manifest(project), rebuild_spine(project), rebuild_toc(project)))]


# Feature: build-commands, Property 18: Generated text does not depend on the CLI locale
# **Validates: Requirements 15.6**
@settings(max_examples=100, deadline=None)
@given(files=_files, language=st.sampled_from(["fr", "en", "de"]))
def test_generated_text_does_not_depend_on_cli_locale(files: list[tuple[str, str, str]], language: str) -> None:
    """Titles, manifest, spine and ToC are the same whether the CLI language is English or French."""
    names = [f"f{i}.xhtml" for i in range(len(files))]
    with tempfile.TemporaryDirectory() as tmp:
        root = make_project(Path(tmp), {n: _file(*f) for n, f in zip(names, files, strict=True)}, language=language)
        make(
            root / "src" / "epub",
            "toc.xhtml",
            f'<html xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}"><head><title>T</title></head><body>'
            '<nav epub:type="toc"><ol/></nav><nav epub:type="landmarks"><ol/></nav></body></html>',
        )
        items = "".join(f'<item id="{n}" href="{n}" media-type="application/xhtml+xml"/>' for n in names)
        itemrefs = "".join(f'<itemref idref="{n}"/>' for n in names)
        make(
            root / "src" / "epub",
            "content.opf",
            '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<dc:language>{language}</dc:language><dc:title>Titre</dc:title></metadata><manifest>"
            f'<item id="toc" href="toc.xhtml" media-type="application/xhtml+xml" properties="nav"/>{items}'
            f"</manifest><spine>{itemrefs}</spine></package>\n",
        )
        results: dict[str, list[str]] = {}
        for locale in ("en", "fr"):
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(i18n, "system_language", lambda locale=locale: locale)
                results[locale] = _generate(root)
    assert results["en"] == results["fr"]
