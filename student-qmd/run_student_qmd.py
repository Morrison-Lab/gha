#!/usr/bin/env python3
"""Write, check, and render the student .qmd files in one command.

The `student-qmd` action runs these three as steps of their own.
`student-copy-render` runs this instead, as one line of its cluster job, so
the runner that submits the job needs neither Quarto nor this Python (gha#2254).

It takes the sources and the options of make_student_qmd.py and
check_student_qmd.py, plus those below, each named as the action's input.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_student_qmd  # noqa: E402
import make_student_qmd  # noqa: E402
from render_alone import render_alone  # noqa: E402
from student_qmd_common import StudentQmdError, parse_bool  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--index-title", default="")
    parser.add_argument("--index-back-href", default="")
    parser.add_argument("--require-answers", default="true")
    parser.add_argument("--check", default="true")
    parser.add_argument("--render", default="true")
    parser.add_argument("--render-to", default="html")
    # The sources and the options that both scripts take pass through to each,
    # and the first script refuses an option that neither knows.
    args, shared = parser.parse_known_args(argv)
    try:
        check = parse_bool(args.check, "check")
        render = parse_bool(args.render, "render")
    except StudentQmdError as err:
        print(f"::error::{err}")
        return 1
    with tempfile.TemporaryDirectory() as scratch:
        written = Path(scratch, "files.txt")
        index = ["--index-title", args.index_title, "--index-back-href", args.index_back_href]
        rc = make_student_qmd.main([*shared, *index, "--list-file", str(written)])
        if rc == 0 and check:
            rc = check_student_qmd.main([*shared, "--require-answers", args.require_answers])
        if rc == 0 and render:
            sys.stdout.flush()  # before Quarto writes to the same log
            rc = render_alone(written, args.render_to)
    return rc


if __name__ == "__main__":
    sys.exit(main())
