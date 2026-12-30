# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for clet.lib.xml_io."""

from __future__ import annotations

from typing import TYPE_CHECKING

from clet.lib.xml_io import XHTML_NS, is_element, local_name, parse_xml, write_xml

if TYPE_CHECKING:
    from pathlib import Path


def test_write_xml_utf8_lf_no_bom(tmp_path: Path) -> None:
    """Output has a declaration, UTF-8 text, no BOM and no CR."""
    root = parse_xml(f'<html xmlns="{XHTML_NS}"><p>é\r\nà</p></html>'.encode())
    out = tmp_path / "a.xhtml"
    write_xml(out, root)
    data: bytes = out.read_bytes()
    assert data.startswith(b"<?xml version='1.0' encoding='utf-8'?>")
    assert not data.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in data
    assert "é".encode() in data


def test_parse_xml_does_not_resolve_entities() -> None:
    """External entities are not expanded."""
    doc = b'<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><r>&x;</r>'
    assert "root" not in (parse_xml(doc).text or "")


def test_write_xml_escapes_cr(tmp_path: Path) -> None:
    """A CR in an attribute is written as a character reference, never raw."""
    root = parse_xml(b"<r/>")
    root.set("a", "x\ry")
    out = tmp_path / "b.xml"
    write_xml(out, root)
    assert b"\r" not in out.read_bytes()


def test_is_element_and_local_name() -> None:
    """Elements give their local name; comments and PIs are not elements and have no name."""
    root = parse_xml(f'<r><a/><x:b xmlns:x="{XHTML_NS}"/><!--c--><?pi d?></r>'.encode())
    plain, namespaced, comment, pi = root
    assert [is_element(n) for n in (plain, namespaced, comment, pi)] == [True, True, False, False]
    assert [local_name(n) for n in (plain, namespaced, comment, pi)] == ["a", "b", "", ""]
