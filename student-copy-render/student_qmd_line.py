"""The student-copy step that writes, checks, and renders the student .qmd files (gha#2254)."""

import re
import shlex

from fail import fail

# Where the composite copies the scripts, inside the checkout that the job receives.
# Quarto skips a directory whose name starts with a dot.
SCRIPT = ".gha-student-qmd/student-qmd/run_student_qmd.py"

# condor-batch returns this directory, and its list of paths is split at commas and refuses spaces.
OUTPUT_DIR_RE = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_./-]*")


def student_qmd_line(sources: str, output_dir: str, options: str) -> str:
    """Quote every word, so the script, not the shell, expands the globs."""
    names = sources.split()
    if not names:
        fail("student-qmd-sources holds only blanks")
    if dashed := [n for n in names if n.startswith("-")]:
        fail(f"student-qmd-sources must hold paths or globs, not {dashed[0]!r}; put an option in student-qmd-options")
    parts = output_dir.split("/")
    if not OUTPUT_DIR_RE.fullmatch(output_dir) or ".." in parts or not set(parts) - {"", "."}:
        fail("student-qmd-output-dir must be a directory inside the checkout, named with letters, digits "
             f"and _ . / -, not {output_dir!r}")
    try:
        words = shlex.split(options)
    except ValueError as err:
        fail(f"student-qmd-options: {err}")
    if any("\n" in w or "\r" in w for w in words):
        fail("student-qmd-options must hold no line break inside quotes")
    if any(w.split("=")[0] == "--output-dir" for w in words):
        fail("set student-qmd-output-dir instead of --output-dir in student-qmd-options")
    if any(w.startswith("-h") or (len(w) > 2 and "--help".startswith(w)) for w in words):
        fail("student-qmd-options must hold no --help, which exits 0 with no file written")
    return shlex.join(["python3", SCRIPT, *words, "--output-dir", output_dir, *names])
