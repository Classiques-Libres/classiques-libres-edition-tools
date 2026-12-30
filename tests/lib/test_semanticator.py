# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the Semanticator rule driver."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from lxml import etree

from clet.errors import SemanticateError
from clet.lib import semanticator
from clet.lib.semantics.edits import Edit, Piece
from clet.lib.typographer import collect
from clet.lib.typography.tracked import TrackedText
from clet.lib.xml_io import XHTML_NS, XML_LANG

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from clet.lib.semantics.semantics_registry import Step
    from clet.lib.typographer import Slot
    from clet.lib.xml_io import Element


def _wrap(pattern: str) -> Step:
    """Return a step turning each match of ``pattern`` into an ``abbr`` edit."""

    def step(tracked: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
        """Propose one edit per match."""
        del slots
        return [
            Edit(m.start(), m.end(), (Piece(m.group(), "abbr", (), None),)) for m in re.finditer(pattern, tracked.text)
        ]

    return step


def _drive(monkeypatch: pytest.MonkeyPatch, tracked: TrackedText, *steps: Step) -> list[Edit]:
    """Register ``steps`` under the key ``xx`` and run the driver."""

    def rules_for(key: str) -> tuple[Step, ...]:
        """Give the steps to ``xx`` only."""
        return steps if key == "xx" else ()

    monkeypatch.setattr(semanticator, "rules_for", rules_for)
    return semanticator.record_edits(tracked, [])


def test_overlaps_left_first_then_longer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Of overlapping edits in one step, the leftmost wins, then the longest."""
    tracked = TrackedText.from_parts([("abcdef", 0, "xx")])
    edits = _drive(monkeypatch, tracked, _wrap("abc"), _wrap("bcde"))
    assert [(e.start, e.end) for e in edits] == [(0, 3)]
    tracked = TrackedText.from_parts([("abcdef", 0, "xx")])

    def step(t: TrackedText, s: Sequence[Slot]) -> list[Edit]:
        """Propose two edits starting at 0."""
        return _wrap("ab")(t, s) + _wrap("abc")(t, s)

    assert [(e.start, e.end) for e in _drive(monkeypatch, tracked, step)] == [(0, 3)]


def test_consumed_range_blocks_later_steps_and_text_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    """A later step cannot reuse a consumed range; the text itself is never mutated."""
    tracked = TrackedText.from_parts([("abcdef", 0, "xx")])
    edits = _drive(monkeypatch, tracked, _wrap("bc"), _wrap("cd"), _wrap("ef"))
    assert [(e.start, e.end) for e in edits] == [(1, 3), (4, 6)]
    assert tracked.text == "abcdef"
    assert [m.lang for m in tracked.meta] == ["xx", None, None, "xx", None, None]


def test_edit_must_stay_in_one_node_and_one_language(monkeypatch: pytest.MonkeyPatch) -> None:
    """Edits crossing nodes, other languages or sentinels are dropped."""
    tracked = TrackedText.from_parts([("ab", 0, "xx"), ("cd", 1, "xx"), ("ef", 2, "yy"), ("\x00", -1, None)])
    edits = _drive(monkeypatch, tracked, _wrap("bc"), _wrap("cd"), _wrap("ef"), _wrap(r"f\x00"))
    assert [(e.start, e.end) for e in edits] == [(2, 4)]


def _splice_p(monkeypatch: pytest.MonkeyPatch, xml: str, step: Step, tmp_path: Path) -> tuple[Element, bool]:
    """Run ``step`` as the ``xx`` Rule_Set on the ``p`` given as ``xml`` and return it with ``changed``."""

    def rules_for(key: str) -> tuple[Step, ...]:
        """Give the step to ``xx`` only."""
        return (step,) if key == "xx" else ()

    monkeypatch.setattr(semanticator, "rules_for", rules_for)
    p = etree.fromstring(xml)
    tracked, slots = collect(p, "xx", key_of=lambda lang: lang)
    return p, semanticator._semanticate_block(tracked, slots, path=tmp_path)  # pyright: ignore[reportPrivateUsage]


def _wrap_typed(pattern: str, *types: str, lang: str | None = None) -> Step:
    """Return a step wrapping each match of ``pattern`` in a ``span`` with the given types and language."""

    def step(tracked: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
        """Propose one edit per match."""
        del slots
        return [
            Edit(m.start(), m.end(), (Piece(m.group(), "span", types, lang),))
            for m in re.finditer(pattern, tracked.text)
        ]

    return step


def test_splice_attributes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Inserted elements get the XHTML namespace, joined ``epub:type`` tokens and ``xml:lang``."""
    xml = f'<p xmlns="{XHTML_NS}">a XIV b<i>x</i> c XV d</p>'
    p, changed = _splice_p(monkeypatch, xml, _wrap_typed("X[IV]+", "z3998:roman", "b", lang="fr"), tmp_path)
    assert changed
    spans = [c for c in p if c.tag == f"{{{XHTML_NS}}}span"]
    assert [s.text for s in spans] == ["XIV", "XV"]
    assert all(s.get(semanticator.EPUB_TYPE) == "z3998:roman b" and s.get(XML_LANG) == "fr" for s in spans)
    assert p.text == "a "
    assert spans[0].tail == " b"
    assert (p[1].tag, p[1].tail) == (f"{{{XHTML_NS}}}i", " c ")
    assert spans[1].tail == " d"


def test_splice_structure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Order, tails and attributes: two matches in a text node, one in a tail, plain pieces kept."""
    xml = f'<p xmlns="{XHTML_NS}">A1 B2<i>x</i> C3</p>'
    p, changed = _splice_p(monkeypatch, xml, _wrap_typed(r"[A-C]\d", "t"), tmp_path)
    assert changed
    assert [c.text for c in p] == ["A1", "B2", "x", "C3"]
    assert [c.tail or "" for c in p] == [" ", "", " ", ""]
    assert p.text == ""
    assert p[0].get(semanticator.EPUB_TYPE) == "t"
    assert p[0].tag == f"{{{XHTML_NS}}}span"


def test_splice_plain_piece_and_no_change(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A plain-only edit rewrites the node; an identical rewrite reports no change."""

    def nbsp(tracked: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
        """Replace the first space by a no-break space."""
        del slots
        i = tracked.text.index(" ")
        return [Edit(i, i + 1, (Piece("\u00a0", None, (), None),))]

    def same(tracked: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
        """Replace the first space by itself."""
        del slots
        i = tracked.text.index(" ")
        return [Edit(i, i + 1, (Piece(" ", None, (), None),))]

    p, changed = _splice_p(monkeypatch, f'<p xmlns="{XHTML_NS}">a b</p>', nbsp, tmp_path)
    assert changed
    assert p.text == "a\u00a0b"
    p, changed = _splice_p(monkeypatch, f'<p xmlns="{XHTML_NS}">a b</p>', same, tmp_path)
    assert not changed
    assert p.text == "a b"


def test_splice_rejected_assignment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A value lxml refuses becomes a SemanticateError."""

    def bad(tracked: TrackedText, slots: Sequence[Slot]) -> list[Edit]:
        """Replace the first character by a control character."""
        del tracked, slots
        return [Edit(0, 1, (Piece("\x01", None, (), None),))]

    with pytest.raises(SemanticateError):
        _splice_p(monkeypatch, f'<p xmlns="{XHTML_NS}">ab</p>', bad, tmp_path)


_OPS = "http://www.idpf.org/2007/ops"


def _doc(body: str, *, lang: str = "fr", root_attrs: str = "") -> Element:
    """Parse an XHTML document with the given ``body`` content."""
    xml = (
        f'<html xmlns="{XHTML_NS}" xml:lang="{lang}"{root_attrs}>'
        f"<head><title>T</title></head><body>{body}</body></html>"
    )
    return etree.fromstring(xml)


def _run(body: str, tmp_path: Path, **kwargs: str) -> tuple[Element, bool]:
    """Semanticate a document and return the root with the changed flag."""
    root = _doc(body, **kwargs)
    return root, semanticator.semanticate_tree(root, path=tmp_path / "f.xhtml")


def _abbr(root: Element) -> Element:
    """Return the first ``abbr`` of a document."""
    abbr = root.find(f".//{{{XHTML_NS}}}abbr")
    assert abbr is not None
    return abbr


@pytest.mark.parametrize(
    ("markup", "epub_type"),
    [
        ('<abbr epub:type="se:era">AD</abbr>', "se:era z3998:initialism"),
        ("<abbr>A.B.</abbr>", "z3998:initialism"),
        ("<abbr>BC</abbr>", "z3998:initialism"),
        ("<abbr>CIA</abbr>", "z3998:acronym"),
        ('<abbr epub:type="z3998:place">USA</abbr>', "z3998:place"),
        ('<abbr epub:type="se:compass">N.E.</abbr>', "se:compass"),
        ("<abbr>M.</abbr>", None),
        ("<abbr>Dr</abbr>", None),
        ("<abbr>A</abbr>", None),
    ],
)
def test_epub_type_tokens(markup: str, epub_type: str | None, tmp_path: Path) -> None:
    """Initialism and acronym tokens are appended once, under their guards."""
    root, _ = _run(f'<p xmlns:epub="{_OPS}">x {markup} y</p>', tmp_path)
    assert _abbr(root).get(semanticator.EPUB_TYPE) == epub_type


@pytest.mark.parametrize(
    ("markup", "eoc"),
    [
        ("<p>Il vient, <abbr>etc.</abbr></p>", True),
        ("<p>« Il vient, <abbr>etc.</abbr> »</p>", True),
        ("<p>Il vient <abbr>etc.</abbr>” fin</p>", False),
        ("<p>Il vient <abbr>etc.</abbr> Demain</p>", True),
        ("<p>Il vient <abbr>etc.</abbr> « Demain</p>", True),
        ("<p>Il vient <abbr>etc.</abbr> demain</p>", False),
        ("<p>Il vient <abbr>etc.</abbr><i> Demain</i></p>", True),
        ("<p>Il vient <abbr>etc.</abbr><code>x</code></p>", False),
        ("<p>Voir <abbr>t.</abbr> II</p>", False),
        ("<p>Voir <abbr>Dr</abbr> Demain</p>", False),
        ("<p>Voir <abbr>p.</abbr> Demain</p>", False),
        ("<p>Voir <abbr>p.</abbr></p>", True),
        ('<p>Voir <abbr epub:type="z3998:name-title">M.</abbr> Dupont</p>', False),
        ("<p>Voir <b><abbr>etc.</abbr></b> Demain</p>", True),
    ],
)
def test_eoc(markup: str, eoc: bool, tmp_path: Path) -> None:
    """The ``eoc`` class follows forms (a) and (b), their exclusions and Protected_Elements."""
    root, _ = _run(markup, tmp_path, root_attrs=f' xmlns:epub="{_OPS}"')
    abbr = _abbr(root)
    assert (abbr.get("class") == "eoc") is eoc


def test_eoc_keeps_existing_class(tmp_path: Path) -> None:
    """The token is appended after the existing class value."""
    root, changed = _run('<p>a <abbr class="x">etc.</abbr></p>', tmp_path)
    assert changed
    assert _abbr(root).get("class") == "x eoc"


def test_other_languages_and_protected_untouched(tmp_path: Path) -> None:
    """An ``abbr`` in German or inside ``code`` is left alone; a French descendant is processed."""
    root, changed = _run('<p>a <abbr>CIA</abbr></p><p xml:lang="fr">b <abbr>FBI</abbr></p>', tmp_path, lang="de")
    assert changed
    abbrs = root.findall(f".//{{{XHTML_NS}}}abbr")
    assert [a.get(semanticator.EPUB_TYPE) for a in abbrs] == [None, "z3998:acronym"]
    root, changed = _run("<p>a <code><abbr>CIA</abbr></code></p>", tmp_path)
    assert not changed


def test_second_pass_adds_nothing(tmp_path: Path) -> None:
    """Running again changes nothing."""
    root, changed = _run("<p>a <abbr>CIA</abbr> b <abbr>etc.</abbr> Demain</p>", tmp_path)
    assert changed
    assert not semanticator.semanticate_tree(root, path=tmp_path / "f.xhtml")


def test_namespace_declared_once_on_root(tmp_path: Path) -> None:
    """``xmlns:epub`` ends up once on the root; other declarations survive; nothing is added without tokens."""
    root, _ = _run("<p>a <abbr>CIA</abbr></p>", tmp_path, root_attrs=' xmlns:foo="urn:foo"')
    assert root.nsmap["epub"] == _OPS
    assert root.nsmap["foo"] == "urn:foo"
    assert etree.tostring(root).count(b"xmlns:epub") == 1
    root, _ = _run("<p>a <abbr>Dr</abbr></p>", tmp_path)
    assert "epub" not in root.nsmap


def test_existing_epub_binding_on_inner_element_moves_to_root(tmp_path: Path) -> None:
    """A binding declared on an inner element is merged into the single root declaration."""
    body = f'<p xmlns:epub="{_OPS}">a <abbr epub:type="se:era">AD</abbr></p><p>b <abbr>CIA</abbr></p>'
    root, _ = _run(body, tmp_path)
    assert etree.tostring(root).count(b"xmlns:epub") == 1
    assert root.nsmap["epub"] == _OPS


def test_foreign_epub_prefix_raises(tmp_path: Path) -> None:
    """``epub`` bound to another namespace is refused."""
    with pytest.raises(SemanticateError):
        _run('<p xmlns:epub="urn:other">a</p>', tmp_path)


def _inner(root: Element) -> str:
    """Return the serialized body content of a document, without namespace declarations."""
    body = root.find(f"{{{XHTML_NS}}}body")
    assert body is not None
    xml = etree.tostring(body, encoding="unicode")
    xml = re.sub(r"\sxmlns(?::\w+)?=\"[^\"]*\"", "", xml)
    return xml.removeprefix("<body>").removesuffix("</body>")


_ROMAN = '<span epub:type="z3998:roman">{}</span>'


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        # Text node, tail, attributes unchanged.
        ('<p class="c">Chapitre XIV fin</p>', f'<p class="c">Chapitre {_ROMAN.format("XIV")} fin</p>'),
        ("<p><i>texte</i> XIV</p>", f"<p><i>texte</i> {_ROMAN.format('XIV')}</p>"),
        # Order: abbreviation then numeral.
        ("<p>Voir t. II</p>", f"<p>Voir <abbr>t.</abbr> {_ROMAN.format('II')}</p>"),
        # A Match never spans two nodes.
        ("<p>M<i>me</i> Dupont</p>", "<p>M<i>me</i> Dupont</p>"),
        # Semantic_Element text is skipped, so the numeral next to it is not wrapped; code is a sentinel.
        ("<p><abbr>Dr</abbr>XIV</p>", "<p><abbr>Dr</abbr>XIV</p>"),
        ("<p><code>x</code> XIV</p>", f"<p><code>x</code> {_ROMAN.format('XIV')}</p>"),
    ],
)
def test_placement(body: str, expected: str, tmp_path: Path) -> None:
    """Matches are spliced into text nodes and tails; nothing else changes."""
    root, _ = _run(body, tmp_path)
    assert _inner(root) == expected


def test_no_root_language_warns(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A document without language is left alone with a warning."""
    root = etree.fromstring(f'<html xmlns="{XHTML_NS}"><body><p>a XIV</p></body></html>')
    with caplog.at_level("WARNING"):
        assert not semanticator.semanticate_tree(root, path=tmp_path / "f.xhtml")
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert b"z3998" not in etree.tostring(root)


def test_language_conflict_warns_and_continues(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """``xml:lang`` and ``lang`` that disagree warn once; the document is still processed."""
    root = etree.fromstring(
        f'<html xmlns="{XHTML_NS}" xml:lang="fr" lang="en"><body><p>a <abbr>CIA</abbr></p></body></html>'
    )
    with caplog.at_level("WARNING"):
        assert semanticator.semanticate_tree(root, path=tmp_path / "f.xhtml")
    assert len(caplog.records) == 1


def test_no_body_warns(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A document without an XHTML ``body`` warns and reports no change."""
    root = etree.fromstring(f'<html xmlns="{XHTML_NS}" xml:lang="fr"><head/></html>')
    with caplog.at_level("WARNING"):
        assert not semanticator.semanticate_tree(root, path=tmp_path / "f.xhtml")
    assert [r.levelname for r in caplog.records] == ["WARNING"]


@pytest.mark.parametrize(
    ("root_xml", "ignored"),
    [
        (f'<html xmlns="{XHTML_NS}" xmlns:epub="{_OPS}"><body epub:type="imprint"/></html>', True),
        (f'<html xmlns="{XHTML_NS}" xmlns:epub="{_OPS}"><body><section epub:type="x toc"/></body></html>', True),
        (f'<html xmlns="{XHTML_NS}" xmlns:epub="{_OPS}"><body><section epub:type="loi"/></body></html>', True),
        (
            f'<html xmlns="{XHTML_NS}" xmlns:epub="{_OPS}"><body><section epub:type="copyright-page"/></body></html>',
            True,
        ),
        # Grandchildren, other tokens, case and a missing body do not count.
        (f'<html xmlns="{XHTML_NS}" xmlns:epub="{_OPS}"><body><div><p epub:type="toc"/></div></body></html>', False),
        (f'<html xmlns="{XHTML_NS}" xmlns:epub="{_OPS}"><body epub:type="chapter"/></html>', False),
        (f'<html xmlns="{XHTML_NS}" xmlns:epub="{_OPS}"><body epub:type="TOC"/></html>', False),
        (f'<html xmlns="{XHTML_NS}"><head/></html>', False),
    ],
)
def test_is_ignored(root_xml: str, ignored: bool) -> None:
    """Ignored_File detection looks at the body and its children only, on whole tokens."""
    assert semanticator.is_ignored(etree.fromstring(root_xml)) is ignored


def test_req_13_6_untouched_and_foreign_french(tmp_path: Path) -> None:
    """``code``, URLs, ``head`` and German text keep their characters; a French descendant of German is processed."""
    body = (
        "<p>a <code>XIV</code> http://x.org/XIV b</p>"
        '<p xml:lang="de">Kapitel XIV <span xml:lang="fr">chapitre XV</span></p>'
    )
    root, changed = _run(body, tmp_path)
    assert changed
    assert _inner(root) == (
        "<p>a <code>XIV</code> http://x.org/XIV b</p>"
        f'<p xml:lang="de">Kapitel XIV <span xml:lang="fr">chapitre {_ROMAN.format("XV")}</span></p>'
    )
    title = root.find(f"{{{XHTML_NS}}}head/{{{XHTML_NS}}}title")
    assert title is not None
    assert title.text == "T"
