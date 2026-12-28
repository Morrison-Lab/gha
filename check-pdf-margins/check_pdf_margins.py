#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Report text that a built site's PDF handouts cut off at the edge of the page.

LaTeX sets a line that does not fit past the margin and carries on, so the
build passes and the end of the line is missing from the PDF (Morrison-Lab/dds#167).
A figure box taller than the page runs past the bottom edge in the same way,
and its caption can be off the page altogether (Morrison-Lab/qwx#50).
What it measures, and why, is in `website/reference/check-pdf-margins.qmd`.

Environment (the composite action sets these from its inputs):

- `PDFM_SITE_DIR`: the built site;
- `PDFM_BASELINE_DIR`: another build of it, or empty; a line cut off there too is not reported;
- `PDFM_FILES`: globs of PDFs, relative to `PDFM_SITE_DIR`;
- `PDFM_SIDE`, `PDFM_BOTTOM`: the least clearance, in points, at the left and right edges
  and at the top and bottom edges;
- `PDFM_FAIL`: `true` (exit 1 on a finding) or `false` (warn only);
- `PDFM_PREVIEW_URL`: the root of the deployed preview, to link each page, or empty;
- `PDFM_REPORT`: where to write the pull request comment, as JSON, or empty.

It exits 2 when an input is wrong or no PDF could be read,
since a check over nothing must not read as a pass.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import pikepdf  # noqa: E402

MARKER = "<!-- check-pdf-margins -->"
WORD = re.compile(r'<word xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="([-\d.]+)" yMax="([-\d.]+)">(.*?)</word>')
CAPTION = re.compile(r"\W*(?:Figure|Table)\s+[\d.]+:")
# A chunk's own figure, which knitr leaves beside the handout that prints it. It has no margins.
CHUNK_FIGURE = re.compile(r"(?:^|/)[^/]+_files/figure-[^/]+/")
SAME_LINE = 3.0  # points between the middles of two words on one line
ROOM = 3000.0  # points added around each page, so that text off the page is read too
SHOWN = 60  # characters of a line that a finding quotes
LISTED = 50  # findings that the comment lists; GitHub caps a comment's length


class UsageError(Exception):
    """A problem with the inputs, reported with exit code 2."""


@dataclass(frozen=True)
class Word:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def middle(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass(frozen=True)
class Finding:
    pdf: str
    page: int
    side: str
    text: str

    @property
    def key(self) -> tuple[str, str, str]:
        """What matches a line to the baseline's: its page moves when text above it does."""
        return self.pdf, self.side, self.text


def widen(pdf: Path, copy: Path) -> list[tuple[float, float]]:
    """Copy the PDF with ROOM around each page, since pdftotext drops text that is off the page.

    Returns each page's own width and height as a reader sees them:
    pdftotext turns the words of a rotated page, but not the size it prints."""
    sizes = []
    with pikepdf.open(pdf) as document:
        for page in document.pages:
            left, bottom, right, top = (float(edge) for edge in page.cropbox)
            page.mediabox = [left - ROOM, bottom - ROOM, right + ROOM, top + ROOM]
            page.cropbox = page.mediabox
            size = (right - left, top - bottom)
            sizes.append(size[::-1] if page.rotation % 180 else size)
        document.save(copy)
    return sizes


def read_pages(pdf: Path) -> list[tuple[float, float, list[Word]]]:
    """The width, height and words of each page, with positions measured from its own corner.

    Raises PdfError or CalledProcessError on an unreadable PDF."""
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "wide.pdf"
        sizes = widen(pdf, copy)
        out = subprocess.run(["pdftotext", "-bbox", str(copy), "-"], check=True, capture_output=True,
                             encoding="utf-8", errors="replace").stdout
    pages: list[tuple[float, float, list[Word]]] = []
    for line in out.splitlines():
        if "<page " in line:
            pages.append((*sizes[len(pages)], []))
        elif (word := WORD.search(line)) and pages:
            pages[-1][2].append(Word(*(float(edge) - ROOM for edge in word.groups()[:4]), html.unescape(word[5])))
    return pages


def sides_past(word: Word, width: float, height: float, side: float, bottom: float) -> list[str]:
    """The edges that the word touches or passes."""
    past = {"right": word.x1 > width - side, "left": word.x0 < side,
            "bottom": word.y1 > height - bottom, "top": word.y0 < bottom}
    return [name for name, hit in past.items() if hit]


def quoted_line(word: Word, words: list[Word], side: str) -> str:
    """The text of the word's line: its end, or its start for a line cut off at the left."""
    line = sorted((w for w in words if abs(w.middle - word.middle) <= SAME_LINE), key=lambda w: w.x0)
    text = " ".join(" ".join(w.text for w in line).split())
    if len(text) <= SHOWN:
        return text
    return text[:SHOWN] if side == "left" else text[-SHOWN:]


def lost_block(words: list[Word]) -> str:
    """The line that names a block of text at and below the bottom edge: a caption, else the first line."""
    lines: list[str] = []
    middles: list[float] = []
    for word in sorted(words, key=lambda w: w.middle):
        if not middles or word.middle - middles[-1] > SAME_LINE:
            middles.append(word.middle)
            lines.append(quoted_line(word, words, "left"))
    return next((text for text in lines if CAPTION.match(text)), lines[0])


def findings_in(name: str, pages, side: float, bottom: float) -> list[Finding]:
    """One finding for each line and edge.

    When a page has text wholly below it, all the text at and below its bottom edge is one finding:
    a figure box taller than the page can put dozens of lines there."""
    found = []
    for number, (width, height, words) in enumerate(pages, start=1):
        if any(word.y0 >= height for word in words):
            found.append(Finding(name, number, "bottom", lost_block([w for w in words if w.y1 > height - bottom])))
            words = [w for w in words if w.y1 <= height - bottom]
        reported: dict[str, list[float]] = {}  # edge -> the middles of the lines reported there
        for word in words:
            for edge in sides_past(word, width, height, side, bottom):
                middles = reported.setdefault(edge, [])
                if all(abs(word.middle - m) > SAME_LINE for m in middles):
                    middles.append(word.middle)
                    found.append(Finding(name, number, edge, quoted_line(word, words, edge)))
    return found


def new_findings(current: list[Finding], baseline: list[Finding]) -> list[Finding]:
    """The findings that the baseline does not hold as often."""
    left = Counter(f.key for f in baseline)
    new = []
    for finding in current:
        if left[finding.key] > 0:
            left[finding.key] -= 1
        else:
            new.append(finding)
    return new


def measure(root: Path, names: list[str], side: float, bottom: float):
    """The findings of each PDF, and the PDFs that could not be read."""
    found: dict[str, list[Finding]] = {}
    unread: list[str] = []
    for name in names:
        try:
            found[name] = findings_in(name, read_pages(root / name), side, bottom)
        except (pikepdf.PdfError, subprocess.CalledProcessError):
            unread.append(name)
    return found, unread


def code(text: str) -> str:
    """Text from a PDF as inline code in a table cell, where a mention or a link does nothing."""
    return "`" + text.replace("`", "'").replace("|", "\\|") + "`"


def render_comment(findings: list[Finding], unread: list[str], compared: bool, preview: str) -> str:
    lines = [MARKER]
    since = " that the published site does not cut off" if compared else ""
    if not findings and not unread:
        lines.append(f"**PDF margins:** no handout cuts off text at the edge of a page{since}.")
    if findings:
        lines += [f"**PDF margins:** {len(findings)} line(s) of the PDF handouts are cut off "
                  f"at the edge of a page{since}, or end so close to it that a printer drops them.",
                  "Break the line of code or the equation, or narrow the table or figure.",
                  "For a figure that runs off the bottom edge, see "
                  "[the check's page](https://morrison-lab.github.io/gha/reference/check-pdf-margins.html).", "",
                  "| Page | Edge | Text, up to the edge |", "| --- | --- | --- |"]
    for f in findings[:LISTED]:
        where = f"{code(f.pdf)}, page {f.page}"
        if preview:
            where = f"[{where}]({preview.rstrip('/')}/{quote(f.pdf)}#page={f.page})"
        lines.append(f"| {where} | {f.side} | {code(f.text)} |")
    if len(findings) > LISTED:
        lines += ["", f"The run's log lists the other {len(findings) - LISTED}."]
    if unread:
        lines += ["", f"**Not checked:** {len(unread)} PDF(s) could not be read.", ""]
        lines += [f"- {code(name)}" for name in unread]
    lines += ["", "---", "_Posted by the `check-pdf-margins` workflow "
              "([Morrison-Lab/gha](https://github.com/Morrison-Lab/gha))._"]
    return "\n".join(lines) + "\n"


def message(text: str) -> str:
    """Text for the message of a workflow command, which `%`, CR and LF would break."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def points(name: str, default: str) -> float:
    value = os.environ.get(name) or default
    if not re.fullmatch(r"\d+(\.\d+)?", value):
        raise UsageError(f"{name} must be a number of points, such as {default}; got '{value}'")
    return float(value)


def directory(name: str) -> Path:
    path = Path(os.environ[name])
    if not path.is_dir():
        raise UsageError(f"{name} '{path}' is not a directory")
    return path


def check() -> int:
    site = directory("PDFM_SITE_DIR")
    baseline = directory("PDFM_BASELINE_DIR") if os.environ.get("PDFM_BASELINE_DIR") else None
    side, bottom = points("PDFM_SIDE", "18"), points("PDFM_BOTTOM", "4")
    globs = (os.environ.get("PDFM_FILES") or "**/*.pdf").split()
    matched = {p.relative_to(site).as_posix() for g in globs for p in site.glob(g) if p.is_file()}
    names = sorted(n for n in matched if not CHUNK_FIGURE.search(n))
    diffscope.refuse_command_names(names)

    current, unread = measure(site, names, side, bottom)
    before, unread_before = {}, []
    if baseline:
        before, unread_before = measure(baseline, [n for n in names if (baseline / n).is_file()], side, bottom)
    findings = [f for name, found in current.items() for f in new_findings(found, before.get(name, []))]

    fail = diffscope.env_flag("PDFM_FAIL", False)
    level = "error" if fail else "warning"
    for f in findings:
        print(f"::{level} file={diffscope.escape_property(f.pdf)},title=Text cut off at the {f.side} edge"
              f"::Page {f.page}: {message(f.text)}")
    for name in unread:
        print(f"::{level} file={diffscope.escape_property(name)}::check-pdf-margins could not read this PDF")
    for name in unread_before:
        print(f"::notice file={diffscope.escape_property(name)}::The published copy of this PDF could not be read, "
              "so every line cut off here is reported")
    if not names:
        print(f"check-pdf-margins: no PDF matches {globs}, so nothing was checked.")
    print(f"check-pdf-margins: read {len(current)} PDF(s); {len(findings)} line(s) cut off"
          f"{' that were not before' if baseline else ''}.")

    if report := os.environ.get("PDFM_REPORT"):
        body = render_comment(findings, unread, baseline is not None, os.environ.get("PDFM_PREVIEW_URL", ""))
        quiet = not findings and not unread
        Path(report).write_text(json.dumps({"marker": MARKER, "quiet": quiet, "body": body}), encoding="utf-8")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"count={len(findings)}\n")
    if unread and not current:
        return 2
    return 1 if fail and (findings or unread) else 0


def main() -> int:
    try:
        return check()
    except UsageError as problem:
        print(f"::error::check-pdf-margins: {message(str(problem))}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
