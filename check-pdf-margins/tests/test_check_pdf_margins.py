"""Tests for check_pdf_margins.py, on small PDFs written here.

Each test page is US Letter (612 x 792 points). A line's position is its left
end and its baseline's distance from the top of the page.
The tests need poppler's pdftotext, as the check does.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "check-common" / "tests"))
from pdf_fixture import HEIGHT, write_pdf  # noqa: E402

SPEC = importlib.util.spec_from_file_location("check_pdf_margins", HERE.parent / "check_pdf_margins.py")
cpm = importlib.util.module_from_spec(SPEC)
sys.modules["check_pdf_margins"] = cpm
SPEC.loader.exec_module(cpm)

# CI sets PDFM_REQUIRE_POPPLER, so a runner that lost poppler fails
# rather than skipping every case.
pytestmark = pytest.mark.skipif(
    not shutil.which("pdftotext") and not os.environ.get("PDFM_REQUIRE_POPPLER"),
    reason="needs poppler's pdftotext",
)

LONG = "this line of code is much too long for the page and so " * 3


def line(words: str, x: float = 72, y: float = 100) -> str:
    return f"BT /F1 11 Tf {x} {HEIGHT - y} Td ({words}) Tj ET"


INSIDE = line("a line that fits")
FOOTER = line("12", x=300, y=HEIGHT - 8)  # as cie prints its page numbers


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Check a site made of {path: pages}, and return the exit code, log and report."""
    def build(name: str, pdfs: dict) -> Path:
        root = tmp_path / name
        root.mkdir()
        for path, pages in pdfs.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            if isinstance(pages, bytes):
                (root / path).write_bytes(pages)
            else:
                write_pdf(root / path, pages)
        return root

    def check(site: dict, baseline: dict | None = None, **env):
        report = tmp_path / "report.json"
        monkeypatch.setenv("PDFM_SITE_DIR", str(build("site", site)))
        monkeypatch.setenv("PDFM_BASELINE_DIR", "" if baseline is None else str(build("base", baseline)))
        monkeypatch.setenv("PDFM_REPORT", str(report))
        monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
        for name, value in env.items():
            monkeypatch.setenv(f"PDFM_{name}", value)
        code = cpm.main()
        return code, capsys.readouterr().out, json.loads(report.read_text()) if report.exists() else None

    return check


def test_text_inside_the_page_passes(run):
    code, log, report = run({"a-handout.pdf": [[INSIDE, FOOTER]]}, FAIL="true")
    assert code == 0
    assert "::" not in log
    assert report["quiet"] is True


def test_each_long_line_is_reported_once_with_its_page(run):
    code, log, report = run({"chapters/a-handout.pdf": [[INSIDE], [line(LONG), line(LONG, y=200)]]})
    assert code == 0
    assert log.count("::warning file=chapters/a-handout.pdf") == 2  # the two lines hold the same text
    assert "Page 2: " in log
    assert report["quiet"] is False
    assert "| `chapters/a-handout.pdf`, page 2 | right |" in report["body"]


@pytest.mark.parametrize("words, x, y, side", [
    ("ends in the margin", 520, 100, "right"),
    ("starts in the margin", 5, 100, "left"),
    ("sits on the edge", 72, HEIGHT - 2, "bottom"),
    ("sits on the edge", 72, 8, "top"),
])
def test_each_edge(run, words, x, y, side):
    code, log, _ = run({"a.pdf": [[INSIDE, line(words, x, y)]]}, FAIL="true")
    assert code == 1
    assert f"::error file=a.pdf,title=Text cut off at the {side} edge::Page 1: " in log


@pytest.mark.parametrize("words, x, y, side", [
    ("starts past the right edge", 700, 200, "right"),
    ("ends before the left edge", -400, 200, "left"),
    ("sits above the page", 72, -50, "top"),
    ("sits below the page", 72, HEIGHT + 50, "bottom"),
])
def test_text_wholly_off_the_page_is_reported(run, words, x, y, side):
    code, log, _ = run({"a.pdf": [[INSIDE, line(words, x, y)]]}, FAIL="true")
    assert code == 1
    assert f"title=Text cut off at the {side} edge::Page 1: {words}" in log


def test_all_the_text_below_a_page_is_one_finding_named_by_its_caption(run):
    lost = [line("a line of code", y=HEIGHT), line("another line", y=HEIGHT + 40)]
    caption = line("Figure 2: Two lines.", y=HEIGHT + 60)
    _, log, _ = run({"a.pdf": [[INSIDE, *lost, caption]], "b.pdf": [[INSIDE, *lost]]})
    assert log.count("title=Text cut off") == 2
    assert "file=a.pdf,title=Text cut off at the bottom edge::Page 1: Figure 2: Two lines." in log
    assert "file=b.pdf,title=Text cut off at the bottom edge::Page 1: a line of code" in log


def test_a_rotated_page_is_measured_as_a_reader_sees_it(run, tmp_path):
    """The first line is 692 points from the left of the turned page, which is 792 wide."""
    source = write_pdf(tmp_path / "source.pdf", [[INSIDE], [line("on the edge", y=8)]])
    with cpm.pikepdf.open(source) as document:
        for page in document.pages:
            page.rotate(90, relative=False)
        document.save(tmp_path / "turned.pdf")
    _, log, _ = run({"a.pdf": (tmp_path / "turned.pdf").read_bytes()})
    assert "Page 1" not in log
    assert "at the right edge::Page 2: " in log


def test_the_margins_are_inputs(run):
    code, _, _ = run({"a.pdf": [[line("ends in the margin", 520, 100)]]}, FAIL="true", SIDE="0")
    assert code == 0


def test_only_new_findings_are_reported(run):
    old = line("an old line in the margin", 480)
    new = line("a new line in the margin", 480, y=200)
    code, log, _ = run({"a.pdf": [[INSIDE], [old, new]], "b.pdf": [[old]]}, {"a.pdf": [[old]]}, FAIL="true")
    assert code == 1
    assert log.count("title=Text cut off") == 2
    assert "file=a.pdf,title=Text cut off at the right edge::Page 2: a new line" in log
    assert "file=b.pdf,title=Text cut off at the right edge::Page 1: an old line" in log


def test_a_second_copy_of_an_old_line_is_new(run):
    copy = line(LONG), line(LONG, y=200)
    code, log, _ = run({"a.pdf": [[*copy]]}, {"a.pdf": [[copy[0]]]}, FAIL="true")
    assert code == 1
    assert log.count("title=Text cut off") == 1


def test_the_same_site_as_baseline_passes(run):
    site = {"a.pdf": [[line(LONG)]]}
    code, log, report = run(site, site, FAIL="true")
    assert code == 0
    assert "0 line(s) cut off that were not before" in log
    assert "that the published site does not cut off" in report["body"]


def test_a_pdf_that_cannot_be_read_is_named(run):
    code, log, report = run({"a.pdf": [[INSIDE]], "broken.pdf": b"not a PDF"}, FAIL="true")
    assert code == 1
    assert "::error file=broken.pdf::" in log
    assert "**Not checked:** 1 PDF(s)" in report["body"]


def test_a_run_that_read_no_pdf_fails(run):
    code, _, _ = run({"broken.pdf": b"not a PDF"})
    assert code == 2


def test_a_site_without_pdfs_says_that_nothing_was_checked(run):
    code, log, _ = run({}, FAIL="true")
    assert code == 0
    assert "so nothing was checked" in log


def test_a_chunk_figure_is_not_a_handout(run):
    at_the_edge = line("density", x=1)
    code, log, report = run({
        "chapters/noise_files/figure-pdf/shift-1.pdf": [[at_the_edge]],
        "chapters/noise_files/noise-handout.pdf": [[INSIDE]],
    }, FAIL="true")
    assert code == 0
    assert "read 1 PDF(s); 0 line(s)" in log
    assert report["quiet"] is True


@pytest.mark.parametrize("env", [{"SIDE": "wide"}, {"BOTTOM": "-1"}])
def test_a_wrong_margin_is_refused(run, env):
    code, log, _ = run({"a.pdf": [[INSIDE]]}, **env)
    assert code == 2
    assert "must be a number of points" in log


def test_a_missing_directory_is_refused(monkeypatch, capsys):
    monkeypatch.setenv("PDFM_SITE_DIR", "no-such-directory")
    assert cpm.main() == 2
    assert "is not a directory" in capsys.readouterr().out


def test_the_comment_links_the_page_and_neutralizes_the_text():
    found = [cpm.Finding("my page-handout.pdf", 3, "right", "a | `b` @someone")]
    body = cpm.render_comment(found, [], False, "https://example.org/pr-1/")
    assert "(https://example.org/pr-1/my%20page-handout.pdf#page=3)" in body
    assert "| `a \\| 'b' @someone` |" in body


def test_a_long_list_is_cut_short():
    found = [cpm.Finding("a.pdf", n, "right", f"line {n}") for n in range(60)]
    body = cpm.render_comment(found, [], False, "")
    assert body.count("| right |") == cpm.LISTED
    assert "lists the other 10." in body
