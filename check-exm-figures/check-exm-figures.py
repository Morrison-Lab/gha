#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag an example div (``#exm-``) that has no figure.

The lab's rule (Ezra, 2026-10-23; Morrison-Lab/gha#1193): nearly every
example div gets a figure of its data, model or results, so the notes show
what the example computes. A justified exception carries a reason.

What counts as a figure inside the div:

- a Markdown image (``![alt](path)``) or an ``<img`` tag;
- a div or chunk labelled ``fig-`` (``{#fig-...}``, ``#| label: fig-...``,
  ``#| fig-cap:`` or ``#| fig-alt:``);
- a cross-reference to a figure (``@fig-...``);
- an include of a figure subfile (``{{< include ..._fig.qmd >}}``).

An example is exempt when its div holds an HTML comment of the form
``<!-- no-figure: reason -->`` with a non-empty reason. A comment with no
reason does not exempt it, and neither does a reason that defers to a figure
or example elsewhere ("the level-set figure of this section draws the
hyperplane"): a figure elsewhere shows the example could be drawn, so the
example draws its own case. Whole paths are exempt through ``paths-ignore``.

The same run flags a crossref div (any theorem-like prefix) whose level 4+
heading has a block, such as an HTML comment, ahead of it: Quarto takes a
heading as the div's title only when it is the first block (gha#1567).

What is not counted: a div inside a code fence, an HTML comment or a
blockquote, and the divs an ``include`` shortcode may pull in at render time.

Design notes, in the model of ``check-one-div-per-subfile``, whose parsing and
git helpers this script imports rather than copies:

- **Diff-scoped by default.** An example div is reported only when it holds a
  line the diff adds, so existing examples are never reflagged. The whole
  file is parsed, since a div opens far above the line that changed. An added
  line whose exact text was also deleted in the same diff is moved, not new,
  and a blank added line is not content.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``EXF_WHOLE_TREE=true`` scans
  every tracked file, which measures how many examples lack a figure.
- **Blocking by default** (``EXF_FAIL`` defaults to true; all annotations fail CI).
- **The search space is reported**: files, lines, examples and examples with
  a figure or an exemption.

Configuration (environment variables, set by the composite action):
  EXF_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  EXF_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  EXF_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  EXF_FAIL          "false" => warn only; default "true".
  EXF_WHOLE_TREE    "true" => scan every tracked matching file in full.
"""

import importlib.util
import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _load_sibling(name: str):
    """Import a sibling check's script, whose directory name has hyphens."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, os.pardir, name, name + ".py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ods = _load_sibling("check-one-div-per-subfile")

# The git and file helpers come from check-common (gha#1856);
# the div and fence parsing still comes from check-one-div-per-subfile.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True

ADVICE = (
    "add a figure of the example's data, model or results, or add "
    "<!-- no-figure: reason --> inside the div, where the reason says why "
    "there is nothing to plot; a figure or example elsewhere that draws "
    "the same thing is not a reason"
)

EXM_RE = re.compile(r"#exm-")
FIGURE_RES = [re.compile(p) for p in (
    r"!\[",
    r"<img\b",
    r"\{#fig-",
    r"^\s*#\|\s*(?:label:\s*fig-|fig-cap\b|fig-alt\b)",
    r"@fig-",
    r"\{\{<\s*include\s+\S*_fig\S*\.qmd",
)]
EXEMPT_RE = re.compile(r"<!--\s*no-figure:\s*(?!-->)\S")
REASON_RE = re.compile(r"<!--\s*no-figure:\s*(.*?)\s*(?:-->|\Z)", re.S)
# A reason that defers to a figure or example elsewhere ("the contour-plot
# example of this section draws ...", "@fig-x already shows ...") says the
# example COULD be drawn, so it is not a reason for having no figure: the
# exemption is for an example with nothing to plot (Ezra, 2026-12-11, on
# Morrison-Lab/lds `exm-hyperplane`, which such a reason left without one).
# It needs a pointer elsewhere: a figure label, a figure or example located
# by section, page or position, or "already" before a drawing verb. A noun
# and a verb alone are not enough, since "this example shows a single
# number" is a nothing-to-plot reason.
_VISUAL = r"\b(?:figures?|examples?|plots?|graphs?|diagrams?)\b"
_LOCATED = (
    r"(?:\b(?:of|in|on)\s+(?:this|the)\s+(?:section|chapter|page|subsection)\b"
    r"|\b(?:below|above|later|earlier|elsewhere|next)\b"
    r"|\b(?:right\s+)?(?:after|before)\s+(?:this|the)\b)"
)
DEFERRAL_RE = re.compile(
    r"@fig-|\bfig-[\w-]+"
    rf"|{_VISUAL}[^.;]*?{_LOCATED}"
    r"|\balready\s+(?:draws?|shows?|plots|depicts?|illustrates?|graphs)\b",
    re.I,
)


class Example(NamedTuple):
    start: int  # 1-based line of the opening fence
    end: int    # 1-based line of the closing fence
    attrs: str


def scan_examples(lines: List[str]) -> List[Example]:
    """Every ``#exm-`` div outside code fences and HTML comments."""
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    stack: List[Tuple[int, str]] = []
    found: List[Example] = []
    for idx, raw in enumerate(lines):
        if fence is None:
            raw, in_comment = ods.strip_comments(raw, in_comment)
        m = ods.FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        dm = ods.DIV_RE.match(raw)
        if not dm:
            continue
        if dm.group(2):
            stack.append((idx + 1, dm.group(2)))
        elif stack:
            start, attrs = stack.pop()
            if EXM_RE.search(attrs):
                found.append(Example(start, idx + 1, attrs))
    return found


XREF_DIV_RE = re.compile(r"#(?:def|thm|lem|prp|cor|cnj|exm|exr|rem)-")
HEADING_RE = re.compile(r"^#{4,6}\s+\S")


def scan_crossref_divs(lines: List[str]) -> List[Example]:
    """Every crossref div (any theorem-like prefix) outside fences and comments."""
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    stack: List[Tuple[int, str]] = []
    found: List[Example] = []
    for idx, raw in enumerate(lines):
        if fence is None:
            raw, in_comment = ods.strip_comments(raw, in_comment)
        m = ods.FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        dm = ods.DIV_RE.match(raw)
        if not dm:
            continue
        if dm.group(2):
            stack.append((idx + 1, dm.group(2)))
        elif stack:
            start, attrs = stack.pop()
            if XREF_DIV_RE.search(attrs):
                found.append(Example(start, idx + 1, attrs))
    return found


def title_blocker(lines: List[str], ex: Example) -> Optional[int]:
    """Line of the first block before a div's level 4+ heading, if any.

    Quarto reads a heading as the div's title only when it is the div's first
    block, so a comment or paragraph ahead of it makes the heading an ordinary
    section heading (gha#1567). Only the div's own text counts: the scan stops
    at a nested div or a code fence.
    """
    first: Optional[int] = None
    for n in range(ex.start + 1, ex.end):
        text = lines[n - 1]
        if not text.strip():
            continue
        if ods.DIV_RE.match(text) or ods.FENCE_RE.match(text):
            return None
        if HEADING_RE.match(text):
            return first
        if first is None:
            first = n
    return None


def has_figure(body: List[str]) -> bool:
    """True when the div's text, outside HTML comments, holds a figure marker.

    A figure named only inside a comment, such as a no-figure reason citing
    ``@fig-x``, draws nothing on the page, so it does not count.
    """
    in_comment = False
    for raw in body:
        line, in_comment = ods.strip_comments(raw, in_comment)
        if any(r.search(line) for r in FIGURE_RES):
            return True
    return False


def is_deferral(reason: str) -> bool:
    """True when a no-figure reason points at a figure drawn somewhere else."""
    return bool(DEFERRAL_RE.search(reason))


def is_exempt(body: List[str]) -> bool:
    """True when the div holds a no-figure comment whose reason is not a deferral.

    The reason is read to the comment's close, across lines, so a deferral on
    a second line of the comment is seen.
    """
    text = "\n".join(body)
    if not EXEMPT_RE.search(text):
        return False
    return any(m.group(1) and not is_deferral(m.group(1))
               for m in REASON_RE.finditer(text))


def scan_file(lines: List[str], keep: Optional[Set[int]]) -> Tuple[List[Example], int]:
    """Examples without a figure that hold a kept line, and examples seen."""
    missing: List[Example] = []
    examples = scan_examples(lines)
    for ex in examples:
        body = lines[ex.start - 1:ex.end]
        if has_figure(body) or is_exempt(body):
            continue
        if keep is None or any(ex.start <= n <= ex.end for n in keep):
            missing.append(ex)
    return missing, len(examples)


def scan_titles(lines: List[str], keep: Optional[Set[int]]) -> List[Tuple[int, str]]:
    """Crossref divs whose title heading has a block ahead of it."""
    bad: List[Tuple[int, str]] = []
    for ex in scan_crossref_divs(lines):
        at = title_blocker(lines, ex)
        if at is None:
            continue
        if keep is None or any(ex.start <= n <= ex.end for n in keep):
            bad.append((at, ex.attrs))
    return bad


def format_message(attrs: str) -> str:
    ident = re.search(r"#exm-[\w:.-]+", attrs)
    name = ident.group(0) if ident else "example"
    return f"Example {name} has no figure. Fix: {ADVICE}"


def title_message(attrs: str) -> str:
    ident = re.search(r"#[a-z]+-[\w:.-]+", attrs)
    name = ident.group(0) if ident else "div"
    return (f"A block precedes the title heading of {name}, so Quarto renders "
            "the title as a section heading. Fix: move the comment or text "
            "after the title")


class Report(NamedTuple):
    findings: List[Tuple[str, int, str]]  # (path, opening line, attrs)
    files: int
    lines: int
    examples: int
    skipped: bool
    titles: List[Tuple[str, int, str]]  # (path, line of the blocking block, attrs)


def run_check(base_ref: str, globs: List[str], ignores: list,
              whole_tree: bool) -> Report:
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        out = diffscope.git_paths(["ls-files", "--", *globs])
        if out is None:
            return Report([], 0, 0, 0, True, [])
        for rel in out:
            if rel and not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, 0, True, [])
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, 0, True, [])
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                             base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, 0, True, [])
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if text.strip() and text not in deleted}

    findings: List[Tuple[str, int, str]] = []
    title_findings: List[Tuple[str, int, str]] = []
    files = lines = examples = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        missing, seen = scan_file(content, keep)
        examples += seen
        findings.extend((rel, ex.start, ex.attrs) for ex in missing)
        title_findings.extend((rel, at, attrs) for at, attrs in scan_titles(content, keep))
    return Report(findings, files, lines, examples, False, title_findings)


def main() -> int:
    base_ref = os.environ.get("EXF_BASE_REF", "").strip()
    globs = os.environ.get("EXF_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("EXF_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("EXF_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("EXF_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the example-figure check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every example the corpus already carries)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(
        f"Examined {report.lines} line(s) across {report.files} file(s), "
        f"{report.examples} example div(s) (scope: {scope})."
    )
    severity = "error" if fail else "warning"
    for rel, line, attrs in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={line}::{format_message(attrs)}")
    for rel, line, attrs in report.titles:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={line}::{title_message(attrs)}")
    if not report.findings and not report.titles:
        print("Every examined example has a figure or a stated exemption, "
              "and no div title has a block ahead of it.")
        return 0
    if report.findings:
        print(f"\n{len(report.findings)} example div(s) have no figure.")
    if report.titles:
        print(f"\n{len(report.titles)} div(s) have a block ahead of the title.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
