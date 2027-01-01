# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Tests the clet CLI sub-command ``build-toc``."""

import logging
import os
import stat
import sys
from pathlib import Path

import pytest
from helpers import assert_one_error, locale_table, make, make_project, records, run_fail, run_main, snapshot

from clet.commands import build_toc
from clet.commands.clet_command import CMD_REGISTRY

_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
_NAV = '<nav epub:type="toc"><ol><li><a href="x">x</a></li></ol></nav><nav epub:type="landmarks"><ol/></nav>'
TOC = f"<html {_NS}><head><title>Toc</title></head><body>{_NAV}</body></html>"


def chapter(name: str, title: str) -> str:
    """Write a body matter chapter document."""
    return (
        f"<html {_NS}><head><title>{name}</title></head><body>"
        f'<section id="{name}" epub:type="bodymatter chapter"><h2>{title}</h2></section></body></html>'
    )


FILES: dict[str, str | bytes] = {"text/a.xhtml": chapter("a", "Un"), "text/b.xhtml": chapter("b", "Deux")}


def project(root: Path, name: str = "p1", *, toc: str = TOC) -> Path:
    """Create a project named ``name`` under ``root`` (two chapters and a Toc_File) and return its directory."""
    directory = root / name
    directory.mkdir()
    make_project(directory, {**FILES, "toc.xhtml": toc})
    items = '<item id="toc" href="toc.xhtml" media-type="application/xhtml+xml" properties="nav"/>' + "".join(
        f'<item id="{Path(n).name}" href="{n}" media-type="application/xhtml+xml"/>' for n in FILES
    )
    refs = "".join(f'<itemref idref="{Path(n).name}"/>' for n in FILES)
    make(
        directory / "src" / "epub",
        "content.opf",
        '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:language>fr</dc:language>'
        f"<dc:title>Titre</dc:title></metadata><manifest>{items}</manifest><spine>{refs}</spine></package>\n",
    )
    return directory


def opf(directory: Path) -> Path:
    """Return the package file of a project."""
    return directory / "src" / "epub" / "content.opf"


def toc_file(directory: Path) -> Path:
    """Return the Toc_File of a project."""
    return directory / "src" / "epub" / "toc.xhtml"


def test_registered_and_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The command is registered and ``-h`` lists its arguments."""
    assert CMD_REGISTRY["build-toc"] is build_toc.BuildToc
    run_fail(monkeypatch, 0, ["build-toc", "-h"])
    out = capsys.readouterr().out
    assert "DIRECTORY" in out
    assert "--stdout" in out


@pytest.mark.parametrize("argv", [[], ["--bogus", "x"]])
def test_usage_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    """No directory and an unknown option are usage errors (exit 2); nothing is modified."""
    project(tmp_path)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 2, ["build-toc", *argv])
    assert "usage" in capsys.readouterr().err.lower()
    assert snapshot(tmp_path) == before


def test_stdout_two_directories(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``-s`` with two directories is a usage error; nothing is modified or printed."""
    one, two = project(tmp_path, "p1"), project(tmp_path, "p2")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 2, ["build-toc", "-s", str(one), str(two)])
    captured = capsys.readouterr()
    assert "usage" in captured.err.lower()
    assert captured.out == ""
    assert snapshot(tmp_path) == before


def test_missing_directories(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Every missing directory is one error naming it; existing directories stay untouched."""
    good = project(tmp_path)
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["build-toc", str(tmp_path / "n1"), str(good), str(tmp_path / "n2")])
    errors = records(caplog, logging.ERROR)
    assert len(errors) == 2
    assert "n1" in errors[0]
    assert "n2" in errors[1]
    assert snapshot(tmp_path) == before


def test_duplicate_directory_and_order(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A directory reached by two spellings is processed once; directories go in the given order; ``-v`` logs them."""
    caplog.set_level(logging.DEBUG)
    one, two = project(tmp_path, "p1"), project(tmp_path, "p2")
    (tmp_path / "x").mkdir()
    run_main(monkeypatch, ["-v", "build-toc", str(two), str(one), str(tmp_path / "x" / ".." / "p2")])
    lines = [m for m in records(caplog, logging.DEBUG) if "processing" in m]
    assert len(lines) == 2
    assert "p2" in lines[0]
    assert "p1" in lines[1]


def test_no_debug_without_verbose(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Without ``-v`` no per-directory debug line is logged."""
    caplog.set_level(logging.INFO)
    run_main(monkeypatch, ["build-toc", str(project(tmp_path))])
    assert not [m for m in records(caplog, logging.DEBUG) if "processing" in m]


def test_stdout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``-s`` prints the complete Toc_File and leaves the files unchanged."""
    directory = project(tmp_path)
    before = snapshot(tmp_path)
    run_main(monkeypatch, ["build-toc", "-s", str(directory)])
    out = capsys.readouterr().out
    assert out.lstrip().startswith(("<?xml", "<html"))
    assert "<head>" in out
    assert out.rstrip().endswith("</html>")
    assert 'href="../text/a.xhtml"' in out or 'href="text/a.xhtml"' in out
    assert "Un" in out
    assert "Deux" in out
    assert 'epub:type="landmarks"' in out
    assert snapshot(tmp_path) == before


def test_writes_toc(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A run writes the ToC and logs one info line per written file."""
    caplog.set_level(logging.INFO)
    directory = project(tmp_path)
    run_main(monkeypatch, ["build-toc", str(directory)])
    content = toc_file(directory).read_text(encoding="utf-8")
    assert "Un" in content
    assert "Deux" in content
    assert 'href="x"' not in content
    assert len(records(caplog, logging.INFO)) == 1
    assert str(toc_file(directory)) in records(caplog, logging.INFO)[0]


def test_extra_head_content_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Req 14.1: head content and other attributes of the Toc_File survive a run."""
    toc = TOC.replace("<head>", '<head><link rel="stylesheet" href="css/x.css"/><meta name="k" content="v"/>')
    directory = project(tmp_path, toc=toc)
    run_main(monkeypatch, ["build-toc", str(directory)])
    content = toc_file(directory).read_text(encoding="utf-8")
    assert 'href="css/x.css"' in content
    assert 'name="k"' in content
    assert "<title>Toc</title>" in content
    assert "Deux" in content


def test_epub_namespace_added_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Req 14.5: a Toc_File without ``xmlns:epub`` gets the declaration exactly once."""
    toc = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Toc</title></head>'
        "<body><nav><ol/></nav><nav><ol/></nav></body></html>"
    )
    directory = project(tmp_path, toc=toc)
    run_main(monkeypatch, ["build-toc", str(directory)])
    content = toc_file(directory).read_text(encoding="utf-8")
    assert content.count("xmlns:epub=") == 1
    assert 'xmlns:epub="http://www.idpf.org/2007/ops"' in content
    assert "Un" in content


@pytest.mark.parametrize("case", ["no-container", "bad-container", "no-rootfile", "escape", "no-package", "wrong-root"])
def test_project_errors_write_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture, case: str
) -> None:
    """A container or package error is one error; no directory is written, even a good earlier one."""
    good = project(tmp_path, "p1")
    bad = project(tmp_path, "p2")
    container = bad / "src" / "META-INF" / "container.xml"
    ns = 'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"'
    match case:
        case "no-container":
            container.unlink()
        case "bad-container":
            container.write_bytes(b"<container>")
        case "no-rootfile":
            container.write_text(f"<container {ns}><rootfiles/></container>", encoding="utf-8")
        case "escape":
            container.write_text(
                f'<container {ns}><rootfiles><rootfile full-path="../../x.opf"/></rootfiles></container>',
                encoding="utf-8",
            )
        case "no-package":
            opf(bad).unlink()
        case _:
            opf(bad).write_text("<other/>", encoding="utf-8")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["build-toc", str(good), str(bad)])
    assert_one_error(caplog, "p2")
    assert snapshot(tmp_path) == before


def test_several_errors_one_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Two malformed Spine_Files in one directory give one error and no write."""
    directory = project(tmp_path)
    for name in ("a", "b"):
        (directory / "src" / "epub" / "text" / f"{name}.xhtml").write_text("<html><p></html>", encoding="utf-8")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["build-toc", str(directory)])
    assert_one_error(caplog, "a.xhtml")
    assert snapshot(tmp_path) == before


def test_all_or_nothing_across_directories(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A Toc_File without two ``nav`` elements in a later directory stops the run; the earlier one is unchanged."""
    one = project(tmp_path, "p1")
    two = project(tmp_path, "p2", toc=f"<html {_NS}><head/><body><nav/></body></html>")
    before = snapshot(tmp_path)
    run_fail(monkeypatch, 1, ["build-toc", str(one), str(two)])
    assert_one_error(caplog, "toc.xhtml")
    assert snapshot(tmp_path) == before


def test_write_failure_restores(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A failed write is one error; the Toc_File already replaced in an earlier directory is restored."""
    one, two = project(tmp_path, "p1"), project(tmp_path, "p2")
    before = snapshot(tmp_path)
    original = Path.replace

    def replace(self: Path, target: Path) -> Path:
        if "p2" in Path(target).parts:
            raise OSError(5, "disk full")
        return original(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    run_fail(monkeypatch, 1, ["build-toc", str(one), str(two)])
    assert_one_error(caplog, "p2", "disk full")
    monkeypatch.undo()
    assert snapshot(tmp_path) == before


def test_unchanged_file_untouched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """An up-to-date Toc_File keeps its bytes and mtime; ``info.no-change`` is logged."""
    caplog.set_level(logging.INFO)
    directory = project(tmp_path)
    run_main(monkeypatch, ["build-toc", str(directory)])
    os.utime(toc_file(directory), ns=(1_000_000_000, 1_000_000_000))
    before = toc_file(directory).read_bytes()
    caplog.clear()
    run_main(monkeypatch, ["build-toc", str(directory)])
    assert toc_file(directory).read_bytes() == before
    assert toc_file(directory).stat().st_mtime_ns == 1_000_000_000
    assert records(caplog, logging.INFO) == [locale_table()[build_toc.__name__]["info.no-change"]]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_permission_bits_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The Toc_File keeps its permission bits when rewritten."""
    directory = project(tmp_path)
    toc_file(directory).chmod(0o600)
    run_main(monkeypatch, ["build-toc", str(directory)])
    assert "Deux" in toc_file(directory).read_text(encoding="utf-8")
    assert stat.S_IMODE(toc_file(directory).stat().st_mode) == 0o600


def test_idempotent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """A second run on the first run's output changes nothing."""
    caplog.set_level(logging.INFO)
    one, two = project(tmp_path, "p1"), project(tmp_path, "p2")
    run_main(monkeypatch, ["build-toc", str(one), str(two)])
    first = snapshot(tmp_path)
    assert len(records(caplog, logging.INFO)) == 2
    caplog.clear()
    run_main(monkeypatch, ["build-toc", str(one), str(two)])
    assert snapshot(tmp_path) == first
    assert records(caplog, logging.INFO) == [locale_table()[build_toc.__name__]["info.no-change"]]
