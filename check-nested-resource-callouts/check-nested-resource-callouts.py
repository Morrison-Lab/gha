#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a Watch or Read callout nested inside a definition, result or other
labeled div.

The lab's rule (Ezra, 2026-12-15, gha#2470): a Watch box (``::: {.videos}``)
or a Read box (``::: {.reading}``) is a unit of its own. It goes in its own
``_<stem>_videos.qmd`` (or ``_<stem>_reading.qmd``) subfile, included right
after the div it explains, so a definition box holds only the definition. The
case was Morrison-Lab/ifp, where 14 definition, example and remark subfiles
held their Watch box inside the div, so it rendered as part of
``def-functional-programming`` and the others (moved out in ifp#40). mcs and
dsc already kept the boxes outside.

What is flagged: a fenced div whose classes include one in ``CNRC_CLASSES``
(default ``videos reading``) that sits inside a div with an ``#id`` (a
definition, theorem, example, remark, exercise, figure or any other labeled
div). A wrapper with no id, such as a ``.content-visible`` or a
``.panel-tabset`` div, is not a parent by itself, but a labeled div around it
still is.

What is not counted: divs inside code fences or HTML comments, and a callout
whose opening fence carries, or follows a line carrying,
``<!-- check-nested-resource-callouts: allow: <reason> -->``.

Design notes, in the model of ``check-inline-examples``:

- **Diff-scoped by default.** A callout is reported when a PR adds any line
  from its opening fence to its closing fence. The whole file is parsed, since
  the parent div opens far above. An added line whose exact text was also
  deleted in the diff counts as moved.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``CNRC_WHOLE_TREE=true`` scans
  the whole tree, which measures how many nested callouts a corpus carries.
- **Blocks by default** (``CNRC_FAIL`` defaults to true): whether a div is
  nested is not a judgment call.

Configuration (environment variables, set by the composite action):
  CNRC_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                     skip the check.
  CNRC_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CNRC_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CNRC_CLASSES       Space-separated callout classes (default:
                     'videos reading').
  CNRC_FAIL          "true" (default) => error annotations and a failing exit;
                     "false" => warnings only.
  CNRC_WHOLE_TREE    "true" => scan every tracked matching file in full.
"""

import os
import re
import sys
from typing import Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd"
DEFAULT_CLASSES = "videos reading"
_DEFAULT_FAIL = True
ALLOW_MARKER = "check-nested-resource-callouts: allow:"

ADVICE = (
    "move the callout to its own _<stem>_{cls}.qmd subfile and include it "
    "right after the div it explains, so that div holds only its own unit; "
    "or add <!-- check-nested-resource-callouts: allow: <reason> --> on the "
    "callout's opening line or the line before it"
)

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
ID_RE = re.compile(r"#([A-Za-z][\w-]*)")
CLASS_RE = re.compile(r"(?:^|[\s{])\.([A-Za-z][\w-]*)")


class Finding(NamedTuple):
    start: int
    end: int
    cls: str
    parent: str


class _Div(NamedTuple):
    start: int
    ident: Optional[str]
    cls: Optional[str]
    parent: Optional[str]
    allowed: bool


def _classes(attrs: str) -> List[str]:
    if attrs.startswith("{"):
        return CLASS_RE.findall(attrs)
    # Bare form (::: videos): the word is the class.
    word = attrs.split()[0] if attrs.split() else ""
    return [word.lstrip(".")] if word else []


def scan(lines: List[str], classes: Iterable[str]) -> List[Finding]:
    """Callouts of a class in ``classes`` nested inside a labeled div."""
    wanted = set(classes)
    findings: List[Finding] = []
    stack: List[_Div] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    for idx, original in enumerate(lines):
        raw = original
        if fence is None:
            raw, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        m = FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        dm = DIV_RE.match(raw)
        if not dm:
            continue
        attrs = dm.group(2)
        if attrs:
            idm = ID_RE.search(attrs) if attrs.startswith("{") else None
            ident = idm.group(1) if idm else None
            parent = next((d.ident for d in reversed(stack) if d.ident), None)
            hit = next((c for c in _classes(attrs) if c in wanted), None)
            allowed = (ALLOW_MARKER in original
                       or (idx > 0 and ALLOW_MARKER in lines[idx - 1]))
            stack.append(_Div(idx + 1, ident, hit, parent, allowed))
        elif stack:
            div = stack.pop()
            if div.cls and div.parent and not div.allowed:
                findings.append(Finding(div.start, idx + 1, div.cls, div.parent))
    return findings


def format_message(found: Finding) -> str:
    return (f"A .{found.cls} callout sits inside the #{found.parent} div, so it "
            f"renders as part of that div. Fix: "
            f"{ADVICE.format(cls=found.cls)}")


# -- Git plumbing ------------------------------------------------------------

compile_ignores = diffscope.compile_ignores
parse_diff = diffscope.parse_diff


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, classes: Iterable[str]) -> Report:
    """Scan files with an added line since ``base_ref``, or all when whole-tree."""
    classes = list(classes)
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return Report([], 0, True)
        for rel in paths:
            if not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if text.strip() and text not in deleted}

    findings: List[Tuple[str, Finding]] = []
    files = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        for found in scan(content, classes):
            if keep is None or any(found.start <= n <= found.end for n in keep):
                findings.append((rel, found))
    return Report(findings, files, False)


def main() -> int:
    base_ref = os.environ.get("CNRC_BASE_REF", "").strip()
    globs = os.environ.get("CNRC_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = compile_ignores(
        diffscope.split_list(os.environ.get("CNRC_PATHS_IGNORE", "")))
    classes = (os.environ.get("CNRC_CLASSES", "").split()
               or DEFAULT_CLASSES.split())
    fail = diffscope.env_flag("CNRC_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CNRC_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree, classes)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the nested-resource-callouts check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every nested callout the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.files} file(s) (scope: {scope}; "
          f"classes: {' '.join(classes)}).")
    severity = "error" if fail else "warning"
    for rel, found in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={found.start}::{format_message(found)}")
    if not report.findings:
        print("No examined callout is nested inside a labeled div.")
        return 0
    print(f"\n{len(report.findings)} nested callout(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
