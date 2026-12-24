"""Tests for check_answer_space.py, on small PDFs written here.

Each test PDF is US Letter (612 x 792 points), drawn with Helvetica text and
filled rectangles; a rectangle stands in for a figure or a block of answer.
Positions are given from the top of the page, as pdftotext reports them.
The tests need poppler's pdftotext and pdftoppm, as the check does.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("check_answer_space", HERE.parent / "check_answer_space.py")
cas = importlib.util.module_from_spec(SPEC)
sys.modules["check_answer_space"] = cas
SPEC.loader.exec_module(cas)

# CI sets CAS_REQUIRE_POPPLER, so a runner that lost poppler fails
# rather than skipping every case.
pytestmark = pytest.mark.skipif(
    not (shutil.which("pdftotext") and shutil.which("pdftoppm"))
    and not os.environ.get("CAS_REQUIRE_POPPLER"),
    reason="needs poppler's pdftotext and pdftoppm",
)

HEIGHT = 792


def text(y: float, words: str, size: float = 11) -> str:
    """A line of text whose top is about y points from the page top."""
    safe = words.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 {size} Tf 72 {HEIGHT - y - size:.1f} Td ({safe}) Tj ET"


def box(y: float, h: float) -> str:
    """A filled rectangle from y to y + h points from the page top."""
    return f"0 g 72 {HEIGHT - y - h:.1f} 300 {h:.1f} re f"


def footer(n: int) -> str:
    return f"BT /F1 10 Tf 300 {HEIGHT - 740 - 10} Td ({n}) Tj ET"


def write_pdf(path: Path, pages: list[list[str]]) -> Path:
    """Write a PDF with one content stream per page."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for ops in pages:
        stream = "\n".join(ops).encode()
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream.decode()}\nendstream")
        content = len(objects)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 {HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content} 0 R >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
    return path


def pair(tmp_path: Path, student: list[list[str]], key: list[list[str]]) -> tuple[Path, Path]:
    return write_pdf(tmp_path / "student.pdf", student), write_pdf(tmp_path / "key.pdf", key)


def run(tmp_path, student, key, monkeypatch, capsys, **env) -> tuple[int, str]:
    s, k = pair(tmp_path, student, key)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    code = cas.main(["--student", str(s), "--key", str(k)])
    return code, capsys.readouterr().out


# Two questions on one page: Question 1's text ends near y = 125.
def two_questions(second_at: float, extra: list[str] | None = None) -> list[list[str]]:
    return [
        [
            text(100, "Question 1 (Two points). Find the slope."),
            text(114, "Show your work."),
            *(extra or []),
            text(second_at, "Question 2 (One point). Name the method."),
            footer(1),
        ]
    ]


def test_enough_room_passes(tmp_path, monkeypatch, capsys):
    page = two_questions(400)
    key = two_questions(400, [box(140, 40)])
    code, out = run(tmp_path, page, key, monkeypatch, capsys)
    assert code == 0, out
    assert "0 question(s) with too little room" in out


def test_room_below_the_minimum_fails(tmp_path, monkeypatch, capsys):
    page = two_questions(200)
    code, out = run(tmp_path, page, page, monkeypatch, capsys)
    assert code == 1, out
    assert "::error" in out and "Question 1 (page 1)" in out
    assert "minimum" in out


def test_the_minimum_is_configurable(tmp_path, monkeypatch, capsys):
    page = two_questions(200)
    code, out = run(tmp_path, page, page, monkeypatch, capsys, CAS_MIN_SPACE="1in")
    assert code == 0, out


def test_room_below_the_ratio_times_the_key_answer_fails(tmp_path, monkeypatch, capsys):
    # About 275 points of room; the key's answer is 200 points, so 300 are needed.
    page = two_questions(400)
    key = two_questions(400, [box(140, 200)])
    code, out = run(tmp_path, page, key, monkeypatch, capsys)
    assert code == 1, out
    assert "1.5 times the key's" in out


def test_a_grading_rubric_is_not_part_of_the_answer(tmp_path, monkeypatch, capsys):
    # The answer is 40 points; the rubric below it is 160 more.
    page = two_questions(400)
    key = two_questions(400, [box(140, 40), text(190, "Grading (2 points):"), box(210, 160)])
    code, out = run(tmp_path, page, key, monkeypatch, capsys)
    assert code == 0, out
    code, out = run(tmp_path, page, key, monkeypatch, capsys, CAS_KEY_STOP="Rubric")
    assert code == 1, out


def test_ratio_zero_leaves_only_the_minimum(tmp_path, monkeypatch, capsys):
    page = two_questions(400)
    key = two_questions(400, [box(140, 200)])
    code, out = run(tmp_path, page, key, monkeypatch, capsys, CAS_RATIO="0")
    assert code == 0, out


def test_a_figure_counts_as_content(tmp_path, monkeypatch, capsys):
    # The figure ends at y = 360, so only about 40 points remain before Question 2.
    page = two_questions(400, [box(140, 220)])
    code, out = run(tmp_path, page, page, monkeypatch, capsys)
    assert code == 1, out
    assert "Question 1" in out


def test_a_section_heading_ends_the_room(tmp_path, monkeypatch, capsys):
    # Question 2 at 330 with a heading at 300: room is measured to the heading.
    page = two_questions(330, [text(300, "Model selection", size=18)])
    monkeypatch.setenv("CAS_MIN_SPACE", "160pt")
    student, key = pair(tmp_path, page, page)
    got = cas.analyze(student, {"Question"})
    assert got["1"].room == pytest.approx(300 - 126, abs=4)
    assert got["1"].content == pytest.approx(26, abs=4)


def test_a_section_s_introduction_is_not_the_last_question_s(tmp_path):
    # Question 2 opens a section on page 2, with an introduction line between
    # the section heading and the question; Question 1 keeps page 1's room.
    page = [
        [text(100, "Question 1 (Two points). Find the slope."), footer(1)],
        [
            text(72, "Written exercises", size=18),
            text(96, "Show your work."),
            text(120, "Question 2 (One point). Name the method."),
            footer(2),
        ],
    ]
    got = cas.analyze(write_pdf(tmp_path / "s.pdf", page), {"Question"})
    assert got["1"].end_page == 0
    assert got["1"].room == pytest.approx(740 - 112, abs=4)


def test_a_question_heading_ends_the_search_for_a_section(tmp_path):
    # A tall line above Question 1 belongs to no section of Question 2.
    page = [[
        text(72, "Model selection", size=18),
        text(100, "Question 1 (Two points). Find the slope."),
        text(300, "Question 2 (One point). Name the method."),
        footer(1),
    ]]
    got = cas.analyze(write_pdf(tmp_path / "s.pdf", page), {"Question"})
    assert got["1"].room == pytest.approx(300 - 112, abs=4)


def test_a_tall_math_line_is_not_a_section_heading(tmp_path):
    # A line of body text with one large glyph (a sum sign) is tall, but its
    # median word is body-sized; on the final it ended Question 29's room at 0.
    baseline = HEIGHT - 125
    mixed = (
        f"BT /F1 11 Tf 72 {baseline} Td (minimizing the sum of squares over all of the points) Tj ET "
        f"BT /F1 22 Tf 400 {baseline - 4} Td (S) Tj ET"
    )
    page = [[text(100, "Question 1 (Two points). Find the slope."), mixed,
             text(300, "Question 2 (One point). Name the method."), footer(1)]]
    student = write_pdf(tmp_path / "s.pdf", page)
    got = cas.analyze(student, {"Question"})
    assert got["1"].room == pytest.approx(300 - 130, abs=6)


def test_the_page_number_is_not_content(tmp_path, monkeypatch, capsys):
    # Question 2 starts a new page; Question 1 has the rest of page 1, to the footer.
    page = [
        [text(100, "Question 1 (Two points). Find the slope."), footer(1)],
        [text(100, "Question 2 (One point). Name the method."), footer(2)],
    ]
    student, key = pair(tmp_path, page, page)
    got = cas.analyze(student, {"Question"})
    assert got["1"].room == pytest.approx(740 - 112, abs=4)
    code, out = run(tmp_path, page, page, monkeypatch, capsys)
    assert code == 0, out


def frame(y: float, h: float) -> str:
    """A callout's left border: a thin bar from y to y + h points from the page top."""
    return f"0 g 60 {HEIGHT - y - h:.1f} 3 {h:.1f} re f"


def test_the_next_question_s_frame_is_not_content(tmp_path, monkeypatch, capsys):
    # Each question sits in a callout whose border starts 5 points above its
    # heading; Question 2's border on page 2 must not end Question 1's room.
    page = [
        [frame(95, 30), text(100, "Question 1 (Two points). Find the slope."), footer(1)],
        [frame(95, 30), text(100, "Question 2 (One point). Name the method."), footer(2)],
    ]
    student, key = pair(tmp_path, page, page)
    got = cas.analyze(student, {"Question"})
    assert got["1"].end_page == 0
    assert got["1"].room == pytest.approx(740 - 125, abs=4)
    code, out = run(tmp_path, page, page, monkeypatch, capsys)
    assert code == 0, out


def test_ink_above_a_gap_is_still_content(tmp_path, monkeypatch, capsys):
    # A figure ending 10 points above Question 2 is Question 1's, not a frame.
    page = [
        [text(100, "Question 1 (Two points). Read the figure."), footer(1)],
        [box(72, 18), text(100, "Question 2 (One point). Name the method."), footer(2)],
    ]
    student, _ = pair(tmp_path, page, page)
    got = cas.analyze(student, {"Question"})
    assert got["1"].end_page == 1
    assert got["1"].room == pytest.approx(10, abs=3)


def test_a_long_answer_is_capped_at_a_page(tmp_path, monkeypatch, capsys):
    # The key's answer is two pages long; a question alone on its page passes.
    page = [
        [text(72, "Question 1 (Ten points). Derive the estimator."), footer(1)],
        [text(72, "Question 2 (One point). Name the method."), footer(2)],
    ]
    key = [
        [text(72, "Question 1 (Ten points). Derive the estimator."), box(90, 640), footer(1)],
        [box(72, 600), footer(2)],
        [text(72, "Question 2 (One point). Name the method."), footer(3)],
    ]
    code, out = run(tmp_path, page, key, monkeypatch, capsys)
    assert code == 0, out


def test_a_capped_answer_still_fails_a_crowded_page(tmp_path, monkeypatch, capsys):
    # The key's answer needs more than a page, so Question 1 needs a page to itself.
    page = two_questions(400)
    key = two_questions(700, [box(140, 520)])
    code, out = run(tmp_path, page, key, monkeypatch, capsys)
    assert code == 1, out
    assert "capped at what a page holds" in out


def test_a_question_that_fills_its_page_fails(tmp_path, monkeypatch, capsys):
    # The question's own figure runs near the page foot, so no page leaves
    # min-space below it; the cap must not lower what it needs below that.
    page = [
        [text(72, "Question 1 (Ten points). Read the figure."), box(90, 600), footer(1)],
        [text(72, "Question 2 (One point). Name the method."), footer(2)],
    ]
    student, _ = pair(tmp_path, page, page)
    assert 0 < cas.analyze(student, {"Question"})["1"].capacity < 2 * 72
    code, out = run(tmp_path, page, page, monkeypatch, capsys)
    assert code == 1, out
    assert "fills its page" in out


def test_warn_only(tmp_path, monkeypatch, capsys):
    page = two_questions(200)
    code, out = run(tmp_path, page, page, monkeypatch, capsys, CAS_FAIL="false")
    assert code == 0
    assert "::warning" in out


def test_no_question_is_an_error(tmp_path, monkeypatch, capsys):
    page = [[text(100, "Problem 1. Find the slope."), footer(1)]]
    code, out = run(tmp_path, page, page, monkeypatch, capsys)
    assert code == 2
    assert "no question heading" in out


def test_other_labels(tmp_path, monkeypatch, capsys):
    page = [[text(100, "Problem 1. Find the slope."), footer(1)]]
    code, out = run(tmp_path, page, page, monkeypatch, capsys, CAS_LABELS="Problem Question")
    assert code == 0, out


def test_a_question_the_key_lacks_is_an_error(tmp_path, monkeypatch, capsys):
    key = [[text(100, "Question 1 (Two points). Find the slope."), footer(1)]]
    code, out = run(tmp_path, two_questions(400), key, monkeypatch, capsys)
    assert code == 2
    assert "has no Question 2" in out


def test_a_mention_mid_line_is_not_a_heading(tmp_path):
    page = [[text(100, "Question 1 (Two points). Continuing from Question 7, find x."), footer(1)]]
    student = write_pdf(tmp_path / "s.pdf", page)
    assert list(cas.analyze(student, {"Question"})) == ["1"]


def test_a_tall_question_heading_is_not_a_section_heading(tmp_path):
    body = [text(160 + 20 * i, "Body text of the second question.") for i in range(3)]
    page = [[text(100, "Question 1", size=18), text(130, "Question 2", size=18), *body, footer(1)]]
    got = cas.analyze(write_pdf(tmp_path / "s.pdf", page), {"Question"})
    assert got["1"].room == pytest.approx(130 - 118, abs=6)


def test_bad_settings_exit_2(tmp_path, monkeypatch, capsys):
    page = two_questions(400)
    for name, value in [("CAS_MIN_SPACE", "2 inches"), ("CAS_RATIO", "lots"), ("CAS_FAIL", "yes")]:
        with monkeypatch.context() as m:
            code, out = run(tmp_path, page, page, m, capsys, **{name: value})
        assert code == 2, (name, out)
        assert name in out


def test_directories_and_globs(tmp_path, monkeypatch, capsys):
    page = two_questions(400)
    for sub in ("assign", "solution"):
        (tmp_path / sub / "Exams").mkdir(parents=True)
        write_pdf(tmp_path / sub / "Exams" / "midterm.pdf", page)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CAS_STUDENT_DIR", "assign")
    monkeypatch.setenv("CAS_KEY_DIR", "solution")
    assert cas.main([]) == 0
    assert "Checked 1 PDF(s)" in capsys.readouterr().out


def test_a_pattern_matching_no_pdf_is_an_error(tmp_path, monkeypatch, capsys):
    (tmp_path / "assign" / "Exams").mkdir(parents=True)
    (tmp_path / "assign" / "Exams" / "midterm.pdf").touch()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CAS_STUDENT_DIR", "assign")
    monkeypatch.setenv("CAS_FILES", "Exams/*.pdf Quizzes/*.pdf")
    assert cas.main([]) == 2
    assert "no student PDF matches Quizzes/*.pdf" in capsys.readouterr().out
    monkeypatch.setenv("CAS_FILES", " ")
    assert cas.main([]) == 2 and "CAS_FILES names no glob" in capsys.readouterr().out


def test_a_missing_key_is_an_error(tmp_path, monkeypatch, capsys):
    (tmp_path / "assign" / "Exams").mkdir(parents=True)
    write_pdf(tmp_path / "assign" / "Exams" / "midterm.pdf", two_questions(400))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CAS_STUDENT_DIR", "assign")
    monkeypatch.setenv("CAS_KEY_DIR", "solution")
    assert cas.main([]) == 2
    assert "has no answer key" in capsys.readouterr().out


def test_lengths():
    assert cas.parse_length("2in", "x") == 144
    assert cas.parse_length("1.5 in", "x") == 108
    assert cas.parse_length("72bp", "x") == 72
    assert cas.parse_length("72.27pt", "x") == pytest.approx(72)
    with pytest.raises(cas.UsageError):
        cas.parse_length("2", "x")


def test_step_summary(tmp_path, monkeypatch, capsys):
    summary = tmp_path / "summary.md"
    code, out = run(tmp_path, two_questions(400), two_questions(400), monkeypatch, capsys,
                    GITHUB_STEP_SUMMARY=str(summary))
    assert code == 0, out
    assert "| Question | Page |" in summary.read_text()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q", *os.environ.get("PYTEST_ARGS", "").split()]))
