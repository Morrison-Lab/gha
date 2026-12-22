#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a chunk option line that sits below the chunk's option block.

knitr and Quarto read ``#|`` chunk options only from the unbroken block of
``#|`` lines at the top of a chunk. A ``#|`` line below any other line, even a
comment or a blank line, is an ordinary comment, so its option is dropped with
no warning. On Morrison-Lab/lds#2920 a ``# nolint start`` comment between
``#| fig-width: 6.5`` and ``#| fig-height: 3.5`` dropped the figure height, and
only a review caught it (lds#2956). lds ran the first version of this check,
and gha#2498 moved it here.

What is flagged, in ``.qmd`` and ``.Rmd`` files: an option line below the
option block of an executable chunk, a fence that opens with ``{r``,
``{python``, or any other ``{engine``. An option line starts with ``#|``, or
with the engine's own comment mark, such as ``//|`` in ``{ojs}``, ``%%|`` in
``{mermaid}``, or ``--|`` in ``{sql}``. A chunk inside an HTML comment counts,
since knitr runs it. The fix is to move the option up into the block, and to
put tool comments such as ``# nolint start`` below it.

What is not flagged:

- an option line inside the block, or a chunk with no options;
- a fence that is not a chunk: ``{{r}}``, ``{=html}``, ``{.r}``, or a plain
  ``r``, and a chunk shown inside a longer fence;
- in a ``{racket}`` chunk, a ``#|`` line with no ``key:`` after it, since
  ``#| ... |#`` is a Racket block comment;
- a line carrying, or following, ``check-chunk-options: allow: <reason>`` in a
  comment. The reason is required.

A finding is in scope when a pull request adds any line from the chunk's
opening fence to the option, since a comment added above an old option is what
drops it. The rest of the diff model (moved lines exempt, skip-not-fall-back)
comes from ``check-write-idiom``, whose engine this script reuses. Blocks by
default (``CCO_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CCO_BASE_REF, CCO_GLOBS, CCO_PATHS_IGNORE, CCO_FAIL, CCO_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring).
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

DEFAULT_GLOBS = "*.qmd *.Rmd"
_DEFAULT_FAIL = True
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"check-chunk-options:\s*allow:\s*(?!-->)\S")

CHUNK_RE = re.compile(r"^\s*(`{3,}|~{3,})\{([A-Za-z][\w-]*)[\s,}]")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
# The engines whose comments do not start with "#", by comment mark.
ENGINES_BY_MARK = {
    "//": "asy cc cpp csharp d3 dot fsharp go groovy java js node ojs rcpp rust sass scala scss stan",
    "--": "haskell lua mysql psql sql",
    "%%": "mermaid",
    "%": "matlab tikz",
}
MARKS = {name: mark for mark, names in ENGINES_BY_MARK.items() for name in names.split()}
KEY_RE = re.compile(r"^\s*[A-Za-z][\w.-]*\s*:")

MESSAGE = (
    "The option line '{option}' sits below the chunk's option block, so knitr "
    "and Quarto read it as a comment and drop the option with no warning "
    "(lds#2956). Move it into the unbroken block of option lines at the top "
    "of the chunk, and put tool comments such as '# nolint start' below the "
    "block. Mark a deliberate use with a 'check-chunk-options: allow: <reason>' "
    "comment."
)


class Finding(NamedTuple):
    line: int
    option: str
    fence_line: int


def option_text(line: str, engine_name: str) -> Optional[str]:
    """What follows the option mark on an option line, else None."""
    line = line.strip()
    for mark in ("#|", MARKS.get(engine_name, "#") + "|"):
        if line.startswith(mark):
            return line[len(mark):]
    return None


def dropped_option(line: str, engine_name: str) -> bool:
    """Whether a line below the option block is written as an option."""
    text = option_text(line, engine_name)
    if text is None:
        return False
    return engine_name != "racket" or KEY_RE.match(text) is not None


def find_all(lines: List[str]) -> List[Finding]:
    """Every option line below its chunk's option block."""
    found: List[Finding] = []
    fence: Optional[str] = None
    engine_name = ""  # empty inside a fence that is not a chunk
    fence_line = 0
    in_options = False
    for number, line in enumerate(lines, 1):
        mark = FENCE_RE.match(line)
        if fence is None:
            if mark:
                chunk = CHUNK_RE.match(line)
                fence, fence_line = mark.group(1), number
                engine_name = chunk.group(2).lower() if chunk else ""
                in_options = True
            continue
        if mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
            fence = None
        elif engine_name and in_options:
            in_options = option_text(line, engine_name) is not None
        elif engine_name and dropped_option(line, engine_name):
            if not (ALLOW_RE.search(line) or ALLOW_RE.search(lines[number - 2])):
                found.append(Finding(number, line.strip(), fence_line))
    return found


def scan_file(lines: List[str], keep: Optional[Set[int]] = None) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)``; ``keep`` holds the added lines."""
    found = [f for f in find_all(lines)
             if keep is None or keep.intersection(range(f.fence_line, f.line + 1))]
    return found, len(lines)


scan_file.wants_scope = True


def format_message(finding: Finding) -> str:
    return MESSAGE.format(option=finding.option)


def main() -> int:
    os.environ.setdefault("CCO_GLOBS", DEFAULT_GLOBS)
    return engine.main(
        scan=scan_file, prefix="CCO_", name="chunk-options",
        clean="No chunk option sits below its chunk's option block.",
        summary="set a chunk option that knitr and Quarto drop.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
