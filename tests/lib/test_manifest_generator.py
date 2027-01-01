# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Example tests for clet.lib.manifest_generator (items, properties, ordering, splice)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest
from helpers import make, make_project, records, xhtml_doc

from clet.errors import BuildError
from clet.lib.manifest_generator import MEDIA_TYPES, generate_manifest, rebuild_manifest
from clet.lib.opf_project import OPF_NS, load_project

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_OPF_HEAD = '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
_METADATA = '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:language>fr</dc:language></metadata>'
_XHTML_NS = "http://www.w3.org/1999/xhtml"


def _items(root: Path, files: Mapping[str, str | bytes]) -> list[dict[str, str]]:
    """Generate the manifest of a project made of ``files`` and return the attributes of each ``item``."""
    manifest = generate_manifest(load_project(make_project(root, dict(files))))
    assert manifest.tag == f"{{{OPF_NS}}}manifest"
    return [{str(k): str(v) for k, v in item.attrib.items()} for item in manifest]


def _hrefs(root: Path, files: Mapping[str, str | bytes]) -> list[str]:
    """Generate the manifest and return the ``href`` of each ``item``."""
    return [item["href"] for item in _items(root, files)]


def _rebuilt(root: Path, opf_body: str) -> str:
    """Write a package file with ``opf_body``, rebuild its manifest and return the new package file text."""
    make_project(root, {"a.css": ""})
    make(root / "src" / "epub", "content.opf", f"{_OPF_HEAD}{opf_body}</package>\n")
    built = rebuild_manifest(load_project(root))
    assert built.output is not None
    return built.output.data.decode("utf-8")


def test_media_type_for_every_suffix(tmp_path: Path) -> None:
    """Req 6.2: every listed suffix gets its media type; XHTML files need real content."""
    files = {f"f{suffix}": xhtml_doc("") if suffix == ".xhtml" else b"" for suffix in MEDIA_TYPES}
    items = _items(tmp_path, files)
    assert {i["href"]: i["media-type"] for i in items} == {f"f{s}": t for s, t in MEDIA_TYPES.items()}
    assert MEDIA_TYPES[".ogg"] == "audio/ogg; codecs=opus"


def test_unknown_and_case_different_suffixes_get_no_item(tmp_path: Path) -> None:
    """Req 6.1, 6.2: suffixes are case-sensitive; unknown files get no item; the package file is not listed."""
    files = {
        "a.txt": "x",
        "b.PNG": b"",
        "c.Xhtml": "x",
        "noext": "x",
        ".hidden.png": b"",
        ".d/e.png": b"",
        "ok.png": b"",
    }
    assert _hrefs(tmp_path, files) == ["ok.png"]


def test_search_key_map_xml(tmp_path: Path) -> None:
    """Req 6.3: an unprefixed ``search-key-map`` root gives the media type and both properties."""
    items = _items(tmp_path, {"skm.xml": "<search-key-map/>"})
    assert items == [
        {
            "href": "skm.xml",
            "id": "skm.xml",
            "media-type": "application/vnd.epub.search-key-map+xml",
            "properties": "glossary search-key-map",
        }
    ]


def test_other_xml_gets_no_item(tmp_path: Path) -> None:
    """Req 6.4: another root, or a namespaced ``search-key-map``, gives no item."""
    files = {"a.xml": "<other/>", "b.xml": '<search-key-map xmlns="urn:x"/>'}
    assert _items(tmp_path, files) == []


def test_href_percent_encoded_per_segment(tmp_path: Path) -> None:
    """Req 6.5: spaces and accents are encoded in each segment, ``/`` stays, the id is the plain file name."""
    items = _items(tmp_path, {"Images/é a.png": b""})
    assert items == [{"href": "Images/%C3%A9%20a.png", "id": "é a.png", "media-type": "image/png"}]


def test_cover_property(tmp_path: Path) -> None:
    """Req 6.6: any file whose stem is ``cover`` gets ``cover-image``; ``covers`` does not."""
    items = _items(tmp_path, {"cover.jpg": b"", "covers.jpg": b""})
    assert [(i["href"], i.get("properties")) for i in items] == [("cover.jpg", "cover-image"), ("covers.jpg", None)]


def test_xhtml_properties_all_found_in_order(tmp_path: Path) -> None:
    """Req 6.7 to 6.11: glossary, mathml, svg and nav together, in the fixed order."""
    page = (
        f'<html xmlns="{_XHTML_NS}" xmlns:epub="http://www.idpf.org/2007/ops" '
        'xmlns:m="http://www.w3.org/1998/Math/MathML"><body>'
        '<section epub:type="glossary"/><img src="a.svg" alt=""/><nav epub:type="toc"/></body></html>'
    )
    (item,) = _items(tmp_path, {"p.xhtml": page})
    assert item["properties"] == "glossary mathml svg nav"


def test_xhtml_without_properties_has_no_attribute(tmp_path: Path) -> None:
    """Req 6.11: no ``properties`` attribute when there is none."""
    (item,) = _items(tmp_path, {"p.xhtml": xhtml_doc("<p>x</p>")})
    assert "properties" not in item


def test_glossary_inside_nav_ignored(tmp_path: Path) -> None:
    """Req 6.7: ``glossary`` with a ``nav`` ancestor-or-self gives no property; ``nav`` needs the ``toc`` token."""
    page = (
        f'<html xmlns="{_XHTML_NS}" xmlns:epub="http://www.idpf.org/2007/ops"><body>'
        '<nav epub:type="glossary"/><nav epub:type="landmarks"><p epub:type="glossary"/></nav></body></html>'
    )
    (item,) = _items(tmp_path, {"p.xhtml": page})
    assert "properties" not in item


def test_non_svg_image_gives_no_svg_property(tmp_path: Path) -> None:
    """Req 6.9: only an ``img`` whose ``src`` ends with ``.svg`` counts."""
    (item,) = _items(tmp_path, {"p.xhtml": xhtml_doc('<img src="a.png" alt=""/>')})
    assert "properties" not in item


def test_natural_order_of_href(tmp_path: Path) -> None:
    """Req 6.12: digit runs compare as integers, on the whole ``href``."""
    files = {"text/ch10.xhtml": xhtml_doc(""), "text/ch2.xhtml": xhtml_doc(""), "a.css": ""}
    assert _hrefs(tmp_path, files) == ["a.css", "text/ch2.xhtml", "text/ch10.xhtml"]


def test_duplicate_file_names_rejected(tmp_path: Path) -> None:
    """Req 6.13: two items with the same file name raise a ``BuildError`` naming both files."""
    project = load_project(make_project(tmp_path, {"images/a.png": b"", "other/a.png": b""}))
    with pytest.raises(BuildError) as error:
        generate_manifest(project)
    assert "images" in str(error.value)
    assert "other" in str(error.value)


def test_same_name_without_item_is_not_a_duplicate(tmp_path: Path) -> None:
    """Req 6.13: files that get no item cannot collide."""
    assert _hrefs(tmp_path, {"a/n.txt": "x", "b/n.txt": "x", "c/n.png": b""}) == ["c/n.png"]


def test_invalid_id_warns_and_continues(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Req 6.14: a name that is not an NCName logs one warning naming the file, and still gets its item."""
    with caplog.at_level(logging.WARNING):
        assert _hrefs(tmp_path, {"1.png": b"", "ok.png": b""}) == ["1.png", "ok.png"]
    (warning,) = records(caplog, logging.WARNING)
    assert "1.png" in warning


def test_rebuild_replaces_every_manifest_at_its_position(tmp_path: Path) -> None:
    """Req 7.1, 7.3: each ``manifest`` is replaced in place; the other nodes stay."""
    text = _rebuilt(tmp_path, f'<manifest><item href="old" id="old" media-type="x"/></manifest>{_METADATA}<manifest/>')
    assert text.count("<manifest>") == 2
    assert text.count('href="a.css"') == 2
    assert "old" not in text
    assert text.index("<manifest>") < text.index("<metadata")
    assert "<dc:language>fr</dc:language>" in text


def test_rebuild_inserts_after_metadata(tmp_path: Path) -> None:
    """Req 7.2: no ``manifest``, a ``metadata`` element: the manifest comes right after it."""
    text = _rebuilt(tmp_path, f"{_METADATA}<spine/>")
    assert text.index("</metadata>") < text.index("<manifest>") < text.index("<spine")


def test_rebuild_inserts_first_without_metadata(tmp_path: Path) -> None:
    """Req 7.2: no ``manifest`` and no ``metadata``: the manifest is the first child of ``package``."""
    text = _rebuilt(tmp_path, "<spine/>")
    assert text.index("<manifest>") < text.index("<spine")


def test_rebuild_shows_manifest_and_is_idempotent(tmp_path: Path) -> None:
    """Req 7.4: the shown text is the bare manifest; a second run on the written file plans no write."""
    root = make_project(tmp_path, {"a.css": ""})
    built = rebuild_manifest(load_project(root))
    assert built.shown.startswith("<manifest")
    assert built.shown.endswith("</manifest>\n")
    assert "<?xml" not in built.shown
    assert built.output is not None
    built.output.path.write_bytes(built.output.data)
    assert rebuild_manifest(load_project(root)).output is None
