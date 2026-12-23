#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Flag a CSV row whose field count differs from the header's (gha#1801).

An unquoted comma in the last field of a new row made it five fields wide under
a four-column header (Morrison-Lab/lds#2220).  Readers drop or shift the extra
field, and the warning came from a chunk whose output was hidden, so nothing in
CI said so.

Each CSV file that a pull request changes is read whole with Python's `csv`
module, since an edit to the header changes what every row should hold.  A file
the pull request leaves alone is not read, so an old malformed file does not
block unrelated work.  Blank rows are skipped, as readr and pandas skip them.

Only files named `*.csv` are read, whatever `globs` says: `content-checks` can
hand every check one shared `globs`, and a page read as CSV would be all
findings.

Env vars: CSVW_BASE_REF, CSVW_WHOLE_TREE, CSVW_GLOBS, CSVW_PATHS_IGNORE,
CSVW_FAIL.
"""

import csv
import os
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check-common"))
import diffscope  # noqa: E402

DEFAULT_GLOBS = "*.csv"
_DEFAULT_FAIL = True
# A changed header can make every row a finding, and GitHub shows ten
# annotations of a step, so the rest of a file's rows are only counted.
MAX_PER_FILE = 5
ADVICE = ('Put double quotes around a field that holds a comma ("a, b"), '
          "or add the missing or remove the extra comma.")


class Finding(NamedTuple):
    line: int
    message: str


def fields(count: int) -> str:
    return f"{count} field{'' if count == 1 else 's'}"


def scan_file(path: Path) -> List[Finding]:
    """The rows of `path` that are not as wide as its header, by first line."""
    findings: List[Finding] = []
    header = 0
    start = 1
    # utf-8-sig drops the byte order mark that Excel writes, which would
    # otherwise hide the quote opening the first field.
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        # strict: a stray or unclosed quote is an error, not part of a field.
        reader = csv.reader(handle, strict=True)
        try:
            for number, row in enumerate(reader, start=1):
                if len(row) == 1 and header != 1 and not row[0].strip():
                    row = []  # only spaces or tabs, which pandas skips like an empty line
                if row and not header:
                    header = len(row)
                elif row and len(row) != header:
                    findings.append(Finding(start, f"Row {number} has {fields(len(row))}, and the header "
                                                   f"has {header}. {ADVICE}"))
                start = reader.line_num + 1
        except csv.Error as error:
            findings.append(Finding(start, f"The row that starts here cannot be read as CSV ({error}), so the "
                                           "rows after it were not checked. Check that each double quote has a "
                                           'partner, and write one inside a field as "".'))
    return findings


def changed_files(base_ref: str, globs: List[str]) -> Optional[List[str]]:
    """The files the diff adds or edits, or None when it cannot be computed."""
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if not base or not base.strip():
        return None
    # A moved file is listed as added: the move is this change's own.
    return diffscope.git_paths(["diff", "--name-only", "--relative", "--no-renames", "--no-ext-diff",
                                "--diff-filter=AM", base.strip(), "--", *globs])


def main() -> int:
    base_ref = os.environ.get("CSVW_BASE_REF", "").strip()
    whole_tree = diffscope.env_flag("CSVW_WHOLE_TREE", False)
    fail = diffscope.env_flag("CSVW_FAIL", _DEFAULT_FAIL)
    globs = os.environ.get("CSVW_GLOBS", "").split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(diffscope.split_list(os.environ.get("CSVW_PATHS_IGNORE", "")))
    # The default limit of 131,072 characters stops at a long text field.
    csv.field_size_limit(2**31 - 1)

    names: Optional[List[str]] = None
    if whole_tree:
        names = diffscope.git_paths(["ls-files", "--", *globs])
    elif base_ref:
        names = changed_files(base_ref, globs)
    if names is None:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the CSV width check for this run "
              f"({reason}; not falling back to a whole-tree scan).")
        return 0

    severity = "error" if fail else "warning"
    read = total = 0
    for name in names:
        path = Path(name)
        if (path.suffix.lower() != ".csv" or diffscope.ignored(name, ignores)
                or path.is_symlink() or not path.is_file()):
            continue
        read += 1
        findings = scan_file(path)
        total += len(findings)
        for line, message in findings[:MAX_PER_FILE]:
            print(f"::{severity} file={diffscope.escape_property(name)},line={line}::{message}")
        if len(findings) > MAX_PER_FILE:
            print(f"{name}: {len(findings) - MAX_PER_FILE} more row(s) like these.")
    scope = "whole tree" if whole_tree else f"files changed since {base_ref}"
    print(f"Read {read} CSV file(s) (scope: {scope}); {total} finding(s).")
    return 1 if total and fail else 0


if __name__ == "__main__":
    sys.exit(main())
