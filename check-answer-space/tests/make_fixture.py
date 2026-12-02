"""Write a student-copy and answer-key tree for the selftest's composite calls.

`roomy/` leaves Question 1 about 275 points of room for a 40-point answer,
which passes; `crowded/` puts Question 2 75 points below Question 1, which
fails the 2in minimum.
Each tree is <root>/<case>/{assign,solution}/Exams/exam.pdf.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_check_answer_space import box, two_questions, write_pdf  # noqa: E402

CASES = {
    "roomy": (two_questions(400), two_questions(400, [box(140, 40)])),
    "crowded": (two_questions(200), two_questions(200)),
}


def main(root: str) -> int:
    for case, (student, key) in CASES.items():
        for profile, pages in (("assign", student), ("solution", key)):
            out = Path(root, case, profile, "Exams")
            out.mkdir(parents=True, exist_ok=True)
            write_pdf(out / "exam.pdf", pages)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
