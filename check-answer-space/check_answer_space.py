#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Fail an exam whose student PDF leaves too little room to write after a question.

It reads the rendered PDFs, because LaTeX drops a `\\vspace` at a page break
(Midterm 3 of Morrison-Lab/mlg, 2026-12-01).
What it measures, and why, is in `website/reference/check-answer-space.qmd`.

Environment (the composite action sets these from its inputs):

- `CAS_STUDENT_DIR`, `CAS_KEY_DIR`: the two render directories;
- `CAS_FILES`: globs of student PDFs, relative to `CAS_STUDENT_DIR`;
- `CAS_LABELS`: the words that open a question heading;
- `CAS_KEY_STOP`: the words that open the line where a key's answer ends;
- `CAS_MIN_SPACE`: a TeX length such as `2in`;
- `CAS_RATIO`: a number, the room needed per unit of answer;
- `CAS_FAIL`: `true` (exit 1 on a finding) or `false` (warn only).

`--student A.pdf --key B.pdf` checks one pair instead, with the same settings.
It exits 2 when no student PDF matches, a key is missing, a PDF holds no
question, or a key lacks a question the student copy has:
a check over nothing must not read as a pass.
"""

from __future__ import annotations

import argparse
import glob
import html
import os
import re
import statistics
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

UNITS_PT = {"pt": 72.0 / 72.27, "bp": 1.0, "in": 72.0, "cm": 72.0 / 2.54, "mm": 72.0 / 25.4, "pc": 12.0 * 72.0 / 72.27}
LENGTH = re.compile(r"^\s*(\d*\.?\d+)\s*(pt|bp|in|cm|mm|pc)\s*$")
NUMBER = re.compile(r"^(\d+(?:\.\d+)*)[.:]?$")
PAGE_RE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">')
LINE_RE = re.compile(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">')
WORD_RE = re.compile(r'<word xMin="[\d.]+" yMin="([\d.]+)" xMax="[\d.]+" yMax="([\d.]+)">(.*?)</word>')
DPI = 72
# The four constants below were set on the eight Fall 2026 exams of
# Morrison-Lab/mlg (Quarto 1.10 PDFs, letter paper), the ones the PR that
# added this check measured; re-check them on those renders before a retune.
INK = 200  # a gray level (of 255) below this is ink
FOOTER_ZONE = 0.85  # a page-number line starts below this fraction of the page height
# A line whose median word is this much taller than the median word is a heading.
# Word height follows font size: body text and math (whose lines are tall but whose
# words are not) stay below it, and a section heading's larger font is above it.
HEADING_SCALE = 1.25
CAPACITY_SLACK = 36.0  # points left for a section heading above a question on a fresh page
TOLERANCE = 1.0  # points of rounding allowed in a comparison
SECTION_INTRO = 3  # lines a section heading may sit above a question, its introduction between
FRAME_REACH = 12.0  # points a question's frame (a callout border) may rise above its heading


class UsageError(Exception):
    """A problem with the inputs or the PDFs, reported with exit code 2."""


@dataclass
class Line:
    x0: float
    y0: float
    x1: float
    y1: float
    words: list[str]
    word_height: float  # the median height of the line's words


@dataclass
class Page:
    width: float
    height: float
    lines: list[Line] = field(default_factory=list)


@dataclass
class Question:
    number: str
    page: int
    y: float
    top: float  # the heading's top, or that of a section heading right above it
    content: float = 0.0  # inked height, in points, summed over its pages
    room: float = 0.0  # blank points after its last inked row, on that page
    capacity: float = 0.0  # the most room a fresh page could give it
    end_page: int = 0


@dataclass
class Finding:
    pdf: Path
    number: str
    page: int
    room: float
    needed: float
    reason: str


def parse_length(text: str, name: str) -> float:
    """Return a TeX length in PDF points (big points)."""
    match = LENGTH.match(text)
    if not match:
        raise UsageError(f"{name} is {text!r}; expected a TeX length such as 2in or 72pt")
    return float(match.group(1)) * UNITS_PT[match.group(2)]


def read_bbox(pdf: Path) -> list[Page]:
    """Return each page's text lines, with positions in points from the top left."""
    result = subprocess.run(
        ["pdftotext", "-bbox-layout", str(pdf), "-"],
        check=True,
        capture_output=True,
        text=True,
    )
    pages: list[Page] = []
    for chunk in result.stdout.split("<page ")[1:]:
        head = PAGE_RE.match("<page " + chunk)
        if not head:
            raise UsageError(f"{pdf}: cannot read a page size from pdftotext's output")
        page = Page(float(head.group(1)), float(head.group(2)))
        for part in chunk.split("<line ")[1:]:
            box = LINE_RE.match("<line " + part)
            if not box:
                continue
            body = part.split("</line>")[0]
            found = WORD_RE.findall(body)
            if not found:
                continue
            words = [html.unescape(w) for _, _, w in found]
            word_height = statistics.median(float(b) - float(a) for a, b, _ in found)
            x0, y0, x1, y1 = (float(g) for g in box.groups())
            page.lines.append(Line(x0, y0, x1, y1, words, word_height))
        pages.append(page)
    return pages


def read_pgm(path: Path) -> list[bool]:
    """Return, for each pixel row of a binary PGM, whether it holds ink."""
    data = path.read_bytes()
    tokens: list[bytes] = []
    pos = 0
    while len(tokens) < 4:
        while data[pos : pos + 1].isspace():
            pos += 1
        if data[pos : pos + 1] == b"#":
            pos = data.index(b"\n", pos) + 1
            continue
        start = pos
        while not data[pos : pos + 1].isspace():
            pos += 1
        tokens.append(data[start:pos])
    if tokens[0] != b"P5":
        raise UsageError(f"{path} is not a binary PGM")
    width, height, maxval = (int(t) for t in tokens[1:])
    if maxval > 255:
        raise UsageError(f"{path} has 16-bit pixels")
    pixels = data[pos + 1 :]
    threshold = INK * maxval // 255
    return [min(pixels[r * width : (r + 1) * width], default=maxval) < threshold for r in range(height)]


def read_ink(pdf: Path, count: int) -> list[list[bool]]:
    """Return each page's inked rows, one row per point."""
    with tempfile.TemporaryDirectory() as tmp:
        prefix = Path(tmp) / "p"
        subprocess.run(
            ["pdftoppm", "-gray", "-r", str(DPI), str(pdf), str(prefix)],
            check=True,
            capture_output=True,
        )
        files = sorted(Path(tmp).glob("p-*.pgm"), key=lambda p: int(p.stem.rsplit("-", 1)[-1]))
        if len(files) != count:
            raise UsageError(f"{pdf}: pdftoppm wrote {len(files)} pages, pdftotext read {count}")
        return [read_pgm(f) for f in files]


def heading_number(line: Line, labels: set[str]) -> str | None:
    """Return the question number a line opens with, or None."""
    if len(line.words) < 2 or line.words[0] not in labels:
        return None
    match = NUMBER.match(line.words[1])
    return match.group(1) if match else None


def stop_lines(pages: list[Page], stops: set[str]) -> list[tuple[int, float]]:
    """Return (page, top) of each line opening with a stop word, in reading order."""
    found = []
    for index, page in enumerate(pages):
        for line in page.lines:
            if line.words and line.words[0].strip(".:()") in stops:
                found.append((index, line.y0))
    return sorted(found)


def section_heading(above: list[Line], labels: set[str], median: float) -> Line | None:
    """Return the section heading among the lines just above a question, or None.

    `above` holds the lines right above the question, nearest last.
    A section heading is a line whose median word is HEADING_SCALE times
    the document's; the lines between it and the question are the
    section's introduction ("Show your work"), so they belong to the
    section and not to the question before it.
    A question heading among them ends the search, and so does a tall line
    that overlaps the line below it, such as a large sum sign set apart from
    the rest of its line of math.
    """
    below = None
    for line in reversed(above):
        if heading_number(line, labels) is not None:
            return None
        if line.word_height > HEADING_SCALE * median:
            if below is not None and line.y1 > below.y0:
                return None
            return line
        below = line
    return None


def find_questions(
    pages: list[Page], labels: set[str]
) -> tuple[list[Question], list[list[tuple[float, float]]], list[float]]:
    """Return the questions in order, each page's masked bands, and each page's foot."""
    heights = [ln.word_height for pg in pages for ln in pg.lines if ln.word_height > 0]
    median = statistics.median(heights) if heights else 0.0
    questions: list[Question] = []
    seen: set[str] = set()
    masks: list[list[tuple[float, float]]] = []
    bottoms: list[float] = []
    for index, page in enumerate(pages):
        mask: list[tuple[float, float]] = []
        bottom = page.height
        for line in page.lines:
            if "".join(line.words).isdigit() and line.y0 > FOOTER_ZONE * page.height:
                mask.append((line.y0, line.y1))
                bottom = min(bottom, line.y0)
        ordered = sorted(page.lines, key=lambda ln: ln.y0)
        for pos, line in enumerate(ordered):
            number = heading_number(line, labels)
            if number is None or number in seen:
                continue
            seen.add(number)
            top = line.y0
            heading = section_heading(ordered[max(0, pos - SECTION_INTRO) : pos], labels, median)
            if heading is not None:
                mask.append((heading.y0, heading.y1))
                top = heading.y0
            questions.append(Question(number, index, line.y0, top))
        masks.append(mask)
        bottoms.append(bottom)
    return questions, masks, bottoms


class InkMap:
    """Inked rows of each page, with masked bands treated as blank."""

    def __init__(self, ink: list[list[bool]], masks: list[list[tuple[float, float]]]):
        self.ink = ink
        self.masks = masks

    def inked(self, page: int, row: int) -> bool:
        if not self.ink[page][row]:
            return False
        return not any(lo - 1 <= row <= hi + 1 for lo, hi in self.masks[page])

    def rows(self, page: int, lo: float, hi: float) -> range:
        return range(max(0, int(lo)), min(len(self.ink[page]), int(hi)))

    def first(self, page: int, lo: float, hi: float) -> int | None:
        return next((r for r in self.rows(page, lo, hi) if self.inked(page, r)), None)

    def last(self, page: int, lo: float, hi: float) -> int | None:
        return next((r for r in reversed(self.rows(page, lo, hi)) if self.inked(page, r)), None)

    def frame_top(self, page: int, top: float) -> float:
        """Raise a question's top through the ink touching it from above.

        A question boxed in a frame (a callout's border) has ink a few
        points above its heading; without this, that border reads as the
        last line of the question before, leaving it no room.
        Only ink with no blank row between it and the heading counts, up
        to FRAME_REACH points.
        """
        row = int(top)
        limit = max(0, int(top - FRAME_REACH))
        while row - 1 >= limit and self.inked(page, row - 1):
            row -= 1
        return min(top, float(row))


def measure(pdf: Path, q: Question, end: tuple[int, float], ink: InkMap, bottoms: list[float], margin: float) -> None:
    """Fill in a question's content height, room and capacity."""
    end_page, end_y = end
    last = None
    for page in range(q.page, end_page + 1):
        lo = q.y if page == q.page else 0.0
        hi = min(end_y if page == end_page else bottoms[page], bottoms[page])
        row = ink.last(page, lo, hi)
        if row is None:
            continue
        start = lo if page == q.page else ink.first(page, lo, hi)
        q.content += row + 1 - start
        last = (page, row, hi, start)
    if last is None:
        raise UsageError(f"{pdf}: Question {q.number} has no ink below its heading")
    page, row, hi, start = last
    q.end_page = page
    q.room = hi - (row + 1)
    q.capacity = bottoms[page] - margin - (row + 1 - start) - CAPACITY_SLACK


def analyze(pdf: Path, labels: set[str], stops: set[str] | None = None) -> dict[str, Question]:
    """Measure every question of one PDF.

    In an answer key, `stops` names the words opening a line (a grading
    rubric's "Grading") where the answer ends, so a rubric does not count
    toward the room a student needs.
    """
    pages = read_bbox(pdf)
    questions, masks, bottoms = find_questions(pages, labels)
    cuts = stop_lines(pages, stops or set())
    ink = InkMap(read_ink(pdf, len(pages)), masks)
    tops = [ink.first(p, 0, bottoms[p]) for p in range(len(pages))]
    margin = min((t for t in tops if t is not None), default=0)
    for q in questions:
        q.top = ink.frame_top(q.page, q.top)
    for i, q in enumerate(questions):
        if i + 1 < len(questions):
            end = (questions[i + 1].page, questions[i + 1].top)
        else:
            end = (len(pages) - 1, bottoms[-1])
        cut = next((c for c in cuts if (q.page, q.y) < c < end), None)
        measure(pdf, q, cut or end, ink, bottoms, margin)
    return {q.number: q for q in questions}


@dataclass
class Settings:
    labels: set[str]
    stops: set[str]
    min_space: float
    ratio: float


def check_pair(student: Path, key: Path, settings: Settings) -> tuple[list[str], list[Finding]]:
    """Return a report row per question and the questions that fail."""
    labels, min_space, ratio = settings.labels, settings.min_space, settings.ratio
    got = analyze(student, labels)
    if not got:
        wanted = " or ".join(sorted(labels))
        raise UsageError(f"{student}: no question heading found (a line opening with {wanted} and a number)")
    ref = analyze(key, labels, settings.stops)
    report: list[str] = []
    findings: list[Finding] = []
    for number, q in got.items():
        if number not in ref:
            raise UsageError(f"{key}: the answer key has no Question {number}")
        answer = max(0.0, ref[number].content - q.content)
        needed = max(min_space, ratio * answer)
        if ratio * answer > min_space:
            reason = f"{ratio:g} times the key's {answer / 72:.2f}in answer"
        else:
            reason = f"the {min_space / 72:.2f}in minimum"
        if needed > q.capacity >= min_space:
            needed = q.capacity
            reason += ", capped at what a page holds below the question"
        elif q.capacity < min_space:
            # No page holds the question with min-space below it, so no cap
            # applies: the question is too long and has to be split or cut.
            reason += "; the question fills its page, so no page leaves min-space below it"
        ok = q.room + TOLERANCE >= needed
        status = "ok" if ok else "too little"
        report.append(
            f"| {number} | {q.end_page + 1} | {q.room / 72:.2f} | {answer / 72:.2f} | {needed / 72:.2f} | {status} |"
        )
        if not ok:
            findings.append(Finding(student, number, q.end_page + 1, q.room, needed, reason))
    return report, findings


def read_flag(name: str, default: str) -> bool:
    value = os.environ.get(name, default).strip().lower()
    if value not in ("true", "false"):
        raise UsageError(f"{name} is {value!r}; expected true or false")
    return value == "true"


def read_ratio() -> float:
    text = os.environ.get("CAS_RATIO", "1.5")
    try:
        ratio = float(text)
    except ValueError:
        raise UsageError(f"CAS_RATIO is {text!r}; expected a number") from None
    if ratio < 0:
        raise UsageError(f"CAS_RATIO is {text!r}; expected a number of 0 or more")
    return ratio


def pairs_from_env() -> list[tuple[Path, Path]]:
    student_dir = Path(os.environ.get("CAS_STUDENT_DIR", "_output/assign"))
    key_dir = Path(os.environ.get("CAS_KEY_DIR", "_output/solution"))
    patterns = os.environ.get("CAS_FILES", "Exams/**/*.pdf").split()
    if not patterns:
        raise UsageError("CAS_FILES names no glob")
    found: set[Path] = set()
    for pattern in patterns:
        matches = glob.glob(str(student_dir / pattern), recursive=True)
        if not matches:
            raise UsageError(f"no student PDF matches {pattern} under {student_dir}")
        found.update(Path(name) for name in matches)
    pairs = []
    for student in sorted(found):
        key = key_dir / student.relative_to(student_dir)
        if not key.is_file():
            raise UsageError(f"{student} has no answer key at {key}")
        pairs.append((student, key))
    return pairs


def run(pairs: list[tuple[Path, Path]], settings: Settings) -> tuple[list[str], list[Finding]]:
    summary: list[str] = []
    findings: list[Finding] = []
    for student, key in pairs:
        report, found = check_pair(student, key, settings)
        findings.extend(found)
        summary.append(f"\n**{student}**\n")
        summary.append("| Question | Page | Room (in) | Key answer (in) | Needed (in) | |")
        summary.append("|---:|---:|---:|---:|---:|---|")
        summary.extend(report)
    return summary, findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--student", type=Path, help="one student PDF (with --key)")
    parser.add_argument("--key", type=Path, help="its answer-key PDF")
    args = parser.parse_args(argv)
    try:
        labels = set(os.environ.get("CAS_LABELS", "Question").split())
        if not labels:
            raise UsageError("CAS_LABELS is empty")
        settings = Settings(
            labels=labels,
            stops=set(os.environ.get("CAS_KEY_STOP", "Grading").split()),
            min_space=parse_length(os.environ.get("CAS_MIN_SPACE", "2in"), "CAS_MIN_SPACE"),
            ratio=read_ratio(),
        )
        fail = read_flag("CAS_FAIL", "true")
        if bool(args.student) != bool(args.key):
            raise UsageError("--student and --key go together")
        pairs = [(args.student, args.key)] if args.student else pairs_from_env()
        summary, findings = run(pairs, settings)
    except (UsageError, subprocess.CalledProcessError, FileNotFoundError) as err:
        print(f"::error::check-answer-space: {err}")
        return 2
    print("\n".join(summary))
    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write("## Room to write after each question\n" + "\n".join(summary) + "\n")
    level = "error" if fail else "warning"
    for f in findings:
        print(
            f"::{level} file={diffscope.escape_property(f.pdf)}::Question {f.number} (page {f.page}) has {f.room / 72:.2f}in of room "
            f"after it; it needs {f.needed / 72:.2f}in ({f.reason}). "
            "Start it on a page of its own (answer-space: page) or give it more space."
        )
    print(f"Checked {len(pairs)} PDF(s); {len(findings)} question(s) with too little room.")
    return 1 if findings and fail else 0


if __name__ == "__main__":
    sys.exit(main())
