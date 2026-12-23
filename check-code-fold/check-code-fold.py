#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag an executed code chunk that sets ``#| code-fold: false``, and, on
request, one that folds its code with no ``code-summary``.

The lab's rule (Ezra, 2026-11-05; Morrison-Lab/psw teaching chapter, "Set
`code-fold` by whether the prose mentions the code"): every executed chunk is
``show`` (the prose mentions the code, so it starts open and can be folded) or
``true`` (the prose does not, so it starts hidden and can be opened).
``false`` removes the toggle and gains nothing, because ``show`` also keeps the
code and its output together.

What is flagged: a ``#| code-fold: false`` option line (also ``FALSE`` or a
quoted ``"false"``) in the option block at the top of a chunk whose fence
names an engine, such as ``{r}``, ``{python}`` or ``{julia}``. A plain fence
has no options. A ``code-fold: false`` anywhere else, such as in front matter,
is not examined.

With ``CCF_REQUIRE_SUMMARY=true`` (off by default) it also flags an
executed chunk whose code folds but that sets no ``code-summary``, so the
toggle says what the hidden code does rather than a site-wide "Show code"
(lds#2849). A chunk folds when it sets ``code-fold: true`` or ``show``, or
sets no ``code-fold`` while ``CCF_DEFAULT_FOLD`` is true (the project's own
``code-fold`` default). A chunk with ``echo: false`` or ``include: false``
shows no code and is skipped, and so is a ``mermaid`` or ``dot`` chunk without
``echo: true``, since Quarto hides a diagram's source by default. The summary
rule reads the options in the chunk header (``{r, echo=FALSE}``) too; an option
line overrides the header. A chunk is reported when the diff adds its
opening fence line or any line of its option block. An edit that only deletes
an option line adds no line, so it is not seen.

``CCF_FLAG_FALSE=false`` turns the ``code-fold: false`` rule off, for a
repository that wants only the summary rule (gha#2111).

Diff-scoped like check-bare-yes-no: only an added line is reported, an
untouched chunk keeps its option, as does a chunk moved whole, and with no base ref the check skips rather
than scanning the whole tree. ``CCF_WHOLE_TREE=true`` measures a corpus.

Configuration (environment variables, set by the composite action):
  CCF_BASE_REF    Git ref/SHA to diff against. Empty and not whole-tree => skip.
  CCF_GLOBS       Space-separated git pathspecs (default: '*.qmd').
  CCF_PATHS_IGNORE  Comma/newline-separated glob patterns of files to
                    skip, matched against the repo-relative path.
  CCF_FAIL        "false" => warnings only; default "true" => exit 1.
  CCF_WHOLE_TREE  "true" => scan every tracked matching file in full.
  CCF_FLAG_FALSE       "false" => do not flag ``code-fold: false`` (default "true").
  CCF_REQUIRE_SUMMARY  "true" => also flag a folded chunk with no code-summary.
  CCF_DEFAULT_FOLD     "true" => a chunk with no code-fold option folds (default "false").
"""

import os
import re
import sys
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
ADVICE = ("set `#| code-fold: show` when the prose mentions the code, "
          "or `#| code-fold: true` when it does not")

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
ENGINE_RE = re.compile(r"^\s*\{[ \t]*[A-Za-z][\w-]*[ \t,}]")
# An option line starts with the engine's comment prefix and a bar:
# `#|` for R, Python and Julia, `//|` for `{ojs}` and `{dot}`, `%%|` for `{mermaid}`.
OPTION_RE = re.compile(r"^[ \t]*(?:#|//|%%)\|(.*)$")
# A `key=value` option in a chunk header, as in `{r, echo=FALSE}`. The bare-string
# alternatives match no key, so text inside a string argument is never an option.
HEADER_KV_RE = re.compile(
    r"([A-Za-z][\w.-]*)[ \t]*=[ \t]*(\"[^\"]*\"|'[^']*'|[^\s,}\"']+)|\"[^\"]*\"|'[^']*'")
# Quarto shows these engines' diagram and hides its source unless `echo: true`.
DIAGRAM_RE = re.compile(r"^\s*\{[ \t]*(?:mermaid|dot)[ \t,}]")
FOLD_FALSE_RE = re.compile(r"^\s*code-fold\s*:\s*[\"']?false[\"']?\s*$", re.IGNORECASE)
OPTION_KV_RE = re.compile(r"^\s*([A-Za-z][\w-]*)\s*:\s*(.*?)\s*$")
SUMMARY_ADVICE = ('add `#| code-summary: "Code: <what the code does>"` so the '
                  'toggle says what the hidden code does')


def fold_false_options(lines: List[str]) -> List[Tuple[int, str]]:
    """``(line number, text)`` of each ``code-fold: false`` option in an executed chunk."""
    found: List[Tuple[int, str]] = []
    fence: Optional[str] = None
    executed = False
    in_options = False
    for idx, raw in enumerate(lines):
        fm = FENCE_RE.match(raw)
        if fence is None:
            if fm:
                fence = fm.group(1)[0]
                executed = bool(ENGINE_RE.match(fm.group(2)))
                in_options = executed
            continue
        if fm and fm.group(1)[0] == fence and not fm.group(2).strip():
            fence = None
            executed = False
            in_options = False
            continue
        if not (executed and in_options):
            continue
        om = OPTION_RE.match(raw)
        if om:
            # A mermaid diagram's source is hidden by default, so it needs no toggle.
            if FOLD_FALSE_RE.match(om.group(1)) and not raw.lstrip().startswith("%%"):
                found.append((idx + 1, raw.strip()))
        else:
            in_options = False
    return found


def _option_value(value: str) -> str:
    """An option value without quotes, in lower case."""
    return value.strip().strip("\"'").strip().lower()


def header_options(info: str) -> Dict[str, str]:
    """The options a chunk fence sets, keyed by name, with R's ``T``/``F`` spelled out."""
    options = {"echo": "false"} if DIAGRAM_RE.match(info) else {}
    for key, value in HEADER_KV_RE.findall(info):
        if not key:
            continue
        value = _option_value(value)
        options[key.lower().replace(".", "-")] = {"t": "true", "f": "false"}.get(value, value)
    return options


def chunk_options(lines: List[str]) -> List[Tuple[int, int, Dict[str, str]]]:
    """``(fence line, last option line, options)`` for each executed chunk.

    The options are those in the chunk header, then the ``#|`` lines at the
    top of the chunk, keyed by name; a later value for the same key wins, as
    knitr reads it.
    """
    chunks: List[Tuple[int, int, Dict[str, str]]] = []
    fence: Optional[str] = None
    options: Optional[Dict[str, str]] = None
    for idx, raw in enumerate(lines):
        fm = FENCE_RE.match(raw)
        if fence is None:
            if fm:
                fence = fm.group(1)[0]
                if ENGINE_RE.match(fm.group(2)):
                    options = header_options(fm.group(2))
                    chunks.append((idx + 1, idx + 1, options))
            continue
        if fm and fm.group(1)[0] == fence and not fm.group(2).strip():
            fence = None
            options = None
            continue
        if options is None:
            continue
        om = OPTION_RE.match(raw)
        if not om:
            options = None
            continue
        chunks[-1] = (chunks[-1][0], idx + 1, options)
        kv = OPTION_KV_RE.match(om.group(1))
        if kv:
            options[kv.group(1).lower()] = _option_value(kv.group(2))
    return chunks


def missing_summaries(lines: List[str], default_fold: bool) -> List[Tuple[int, int]]:
    """``(fence line, last option line)`` of each executed chunk that folds but
    sets no code-summary."""
    found: List[Tuple[int, int]] = []
    for number, last, options in chunk_options(lines):
        if options.get("echo") == "false" or options.get("include") == "false":
            continue
        fold = options.get("code-fold")
        folds = fold in ("true", "show") if fold is not None else default_fold
        if folds and not options.get("code-summary"):
            found.append((number, last))
    return found


def chunk_start(lines: List[str], number: int) -> int:
    """The line of the fence whose option block holds line ``number``."""
    start = number
    while start > 1 and OPTION_RE.match(lines[start - 1]):
        start -= 1
    return start


def chunk_end(lines: List[str], start: int) -> int:
    """The last line of the code in the chunk that opens on line ``start``.

    Its closing fence is left out: git may match it with a neighbor's.
    """
    opener = FENCE_RE.match(lines[start - 1])
    for number in range(start + 1, len(lines) + 1):
        fm = FENCE_RE.match(lines[number - 1])
        if opener and fm and fm.group(1)[0] == opener.group(1)[0] and not fm.group(2).strip():
            return number - 1
    return len(lines)


def is_moved_chunk(lines: List[str], number: int, keep: diffscope.AddedLines) -> bool:
    """Whether the diff moves the whole chunk whose fence or options hold line ``number``."""
    start = chunk_start(lines, number)
    return keep.moved(lines, start, chunk_end(lines, start))


def wanted_lines(base_ref: str, globs: List[str], whole_tree: bool
                 ) -> Optional[Dict[str, Optional[diffscope.AddedLines]]]:
    """Files to scan, each with its added lines (None = every line)."""
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        return None if paths is None else {p: None for p in paths}
    if not base_ref:
        return None
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
    if not base or not base.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              base.strip(), "--", *globs])
    return None if diff is None else diffscope.added_blocks(diff)


_flag = diffscope.env_flag


def main() -> int:
    base_ref = os.environ.get("CCF_BASE_REF", "").strip()
    globs = os.environ.get("CCF_GLOBS", DEFAULT_GLOBS).split() or [DEFAULT_GLOBS]
    fail = _flag("CCF_FAIL", True)
    whole = _flag("CCF_WHOLE_TREE", False)
    flag_false = _flag("CCF_FLAG_FALSE", True)
    require_summary = _flag("CCF_REQUIRE_SUMMARY", False)
    default_fold = _flag("CCF_DEFAULT_FOLD", False)
    if not (flag_false or require_summary):
        print("::warning::check-code-fold: flag-false and require-summary are both "
              "off, so no rule runs.")
        return 0
    wanted = diffscope.drop_ignored(wanted_lines(base_ref, globs, whole),
                                    "CCF_PATHS_IGNORE")
    if wanted is None:
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the code-fold check for this run "
              f"({'could not diff against ' + repr(base_ref) if base_ref else 'no base-ref given'}).")
        return 0
    severity = "error" if fail else "warning"
    findings = 0
    for rel in sorted(wanted):
        try:
            with open(rel, encoding="utf-8", errors="replace") as handle:
                lines = handle.read().split("\n")
        except OSError:
            continue
        keep = wanted[rel]
        for number, text in fold_false_options(lines) if flag_false else ():
            if keep is None or (number in keep and not is_moved_chunk(lines, number, keep)):
                findings += 1
                print(f"::{severity} file={diffscope.escape_property(rel)},line={number}::Chunk sets "
                      f"'{text[:40]}'. Fix: {ADVICE}.")
        if not require_summary:
            continue
        for number, last in missing_summaries(lines, default_fold):
            if keep is None or (any(number <= n <= last for n in keep)
                                and not is_moved_chunk(lines, number, keep)):
                findings += 1
                print(f"::{severity} file={diffscope.escape_property(rel)},line={number}::Chunk folds its "
                      f"code but sets no code-summary. Fix: {SUMMARY_ADVICE}.")
    print(f"Examined {len(wanted)} file(s); {findings} code-fold finding(s) flagged.")
    return 1 if findings and fail else 0


if __name__ == "__main__":
    sys.exit(main())
