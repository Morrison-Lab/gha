#!/usr/bin/env python3
"""Write a student-copy check's condor-batch steps: missing R packages, both profiles, each question,
the student .qmd files, the check.

Inputs come from the student-copy-render composite's SC_* environment. The first question
renders alone so the pre-render scripts finish first; the rest run in parallel, `batch-size` to each
`quarto render`. Each writes its own
page and `_files` folder, but they share `.quarto/` and the output directory, so a post-render script
that reads the whole output directory can see another question's half-written page.
"""

import os

from fail import fail
from fragment_line import fragment_line
from list_path import list_path
from read_names import read_names
from renv_line import renv_line
from student_qmd_line import student_qmd_line
from whole_number import whole_number


def build(env: dict[str, str]) -> list[str]:
    check = env.get("SC_CHECK", "").strip()
    if not check:
        fail("check is required")
    if "\n" in check or "\r" in check:
        fail("check must be one line; condor-batch runs each line in its own shell")
    parallel = whole_number("parallel", env.get("SC_PARALLEL", "4"), "4")
    minutes = whole_number("fragment-minutes", env.get("SC_FRAGMENT_MINUTES", "20"), "20")
    batch = whole_number("batch-size", env.get("SC_BATCH_SIZE", "10"), "10")
    documents = env.get("SC_DOCUMENTS", "all").strip()
    if documents == "all":
        renders = ["quarto render", "quarto render --profile solution"]
    else:
        read = read_names(f"cat -- {list_path('documents', documents)}", "document to render")
        read += 'if [ -z "$files" ]; then echo "No documents to render."; fi; '
        renders = [f'{read}printf "%s" "$files" | xargs -r -d "\\n" -I{{}} quarto render {{}}{p}'
                   for p in ("", " --profile solution")]
    fragments = env.get("SC_FRAGMENTS", "all").strip()
    glob = env.get("SC_FRAGMENT_GLOB", "exercises/*/_exr-*.qmd").strip()
    sources = env.get("SC_STUDENT_QMD_SOURCES", "")
    output_dir = env.get("SC_STUDENT_QMD_OUTPUT_DIR", "_student-qmd")
    student = [student_qmd_line(sources, output_dir, env.get("SC_STUDENT_QMD_OPTIONS", ""))] if sources else []
    return [renv_line(), *renders, fragment_line(fragments, glob, parallel, minutes, batch), *student, check]


if __name__ == "__main__":
    print("\n".join(build(dict(os.environ))))
