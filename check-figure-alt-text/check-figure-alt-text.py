#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a figure or image that a PR adds with no text alternative.

WCAG 2.1 success criterion 1.1.1 (Non-text Content) asks for a text
alternative for every image, and the 2024 ADA Title II rule makes WCAG 2.1 AA
the standard for public universities' web content (89 FR 31320). Quarto
writes an image's alt text from ``fig-alt``, so the check looks for it
(Morrison-Lab/gha#2510).

Three forms are reported:

- a Markdown image whose alt text is empty, ``![](plot.png)``, with no
  ``fig-alt`` in its attribute block;
- an HTML ``<img>`` tag with no ``alt`` attribute (``alt=""`` marks a
  decorative image and passes);
- an executable code chunk that makes a figure, one whose label starts with
  ``fig-`` or that sets ``fig-cap``, with no ``fig-alt``. knitr falls back to
  the caption, but the caption then reads twice to a screen reader and says
  what the figure is for rather than what it shows, so the lab writes
  ``fig-alt`` (ai-config's ``alt-text`` skill: alt text complements the
  caption, never duplicates it).

Chunk options are read from ``#|``, ``%%|`` and ``//|`` lines, in either
spelling (``fig-alt`` or ``fig.alt``), and from the chunk header
(``{r fig-x, fig.alt="..."}``).

What is not read: the inside of a non-executable fence, a code span, and an
HTML comment.

``<!-- check-figure-alt-text: allow: <reason> -->`` on the flagged line, or on
the line before it (for a chunk, the line before its opening fence), exempts
it. A pragma with no reason exempts nothing.

Design notes, in the model of ``check-equation-labels``:

- **Diff-scoped by default.** A finding is reported when a line of it (for a
  chunk, any line from its opening fence through its closing one) is a line
  the diff adds. A moved line (deleted with the same text) is not new.
- **Skip, not fall back.** With no base ref, or an uncomputable diff, the
  check skips with a warning. ``CFA_WHOLE_TREE=true`` measures a corpus.
- **Fails by default** (``CFA_FAIL`` defaults to true).
- **Presence, not quality.** It cannot tell good alt text from bad, so a
  reviewer still reads the alt text against the figure.

Configuration (environment variables, set by the composite action):
  CFA_BASE_REF, CFA_GLOBS, CFA_PATHS_IGNORE, CFA_FAIL, CFA_WHOLE_TREE.
"""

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

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

DEFAULT_GLOBS = "*.qmd *.md *.Rmd"
_DEFAULT_FAIL = True

ALLOW_RE = re.compile(r"<!--\s*check-figure-alt-text:\s*allow:\s*(\S[^>]*?)\s*-->")
# A Markdown image: ![alt](target "title"){attrs}. The alt text may not hold
# a bracket, which a lab figure's alt never does.
IMAGE_RE = re.compile(r"!\[([^\[\]]*)\]\([^)]*\)(\{[^}]*\})?")
IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.I)
IMG_OPEN_RE = re.compile(r"<img\b[^>]*$", re.I)
# `alt=` as a whole attribute name, so `data-alt=` and `x-alt=` do not count.
ALT_ATTR_RE = re.compile(r"(?<![\w-])alt\s*=", re.I)
FIG_ALT_ATTR_RE = re.compile(r"\bfig-alt\s*=\s*(\"[^\"]*\S[^\"]*\"|'[^']*\S[^']*'|[^\s\"'}]+)")
# A chunk option line: `#| key: value`, also `%%|` (mermaid) and `//|` (dot).
OPTION_RE = re.compile(r"^\s*(?:#|%%|//)\|\s*([\w.-]+)\s*:\s*(.*?)\s*$")
# Any chunk option line, with the indent after the `#|` and the rest.
OPTION_LINE_RE = re.compile(r"^\s*(?:#|%%|//)\|( *)(\S.*?)\s*$")


class Finding(NamedTuple):
    start: int  # 1-based first line
    end: int    # 1-based last line
    kind: str   # "image", "img-tag" or "chunk"
    excerpt: str


class _Pending(NamedTuple):
    start: int    # 0-based line the construct opens on
    kind: str     # "image" or "img-tag"
    text: str     # its text so far
    closer: str   # the character that closes it
    excerpt: str  # what the finding quotes


def _norm(key: str) -> str:
    return key.replace(".", "-").lower()


def _header_options(info: str) -> Dict[str, str]:
    """Options in an executable chunk's header, such as ``{r fig-x, fig.alt="a"}``."""
    inner = info.strip()[1:]
    inner = inner[:-1] if inner.endswith("}") else inner
    parts = [p.strip() for p in re.split(r",(?=(?:[^\"']|\"[^\"]*\"|'[^']*')*$)", inner)]
    engine_and_rest = parts[0].split(None, 1) if parts else []
    # Drop the engine name; what follows it is a label or the first option.
    parts = engine_and_rest[1:] + parts[1:]
    opts: Dict[str, str] = {}
    for part in parts:
        if "=" in part:
            key, value = part.split("=", 1)
            opts[_norm(key.strip())] = value.strip().strip("\"'")
        elif part and "label" not in opts:
            opts["label"] = part
    return opts


def _has_value(value: Optional[str]) -> bool:
    return value is not None and value.strip().strip("\"'").strip() != ""


def _allowed(lines: List[str], line: int) -> bool:
    """Whether an allow pragma with a reason sits on or just above ``line`` (0-based)."""
    for j in (line, line - 1):
        if 0 <= j < len(lines) and ALLOW_RE.search(lines[j]):
            return True
    return False


def _chunk_finding(lines: List[str], start: int, end: int, info: str,
                   options: Dict[str, str]) -> Optional[Finding]:
    opts = {**_header_options(info), **options}
    label = opts.get("label", "").strip("\"' ")
    is_figure = label.startswith("fig-") or _has_value(opts.get("fig-cap"))
    if not is_figure or _has_value(opts.get("fig-alt")) or _allowed(lines, start):
        return None
    name = label or opts.get("fig-cap", "").strip("\"' ")[:50]
    return Finding(start + 1, end + 1, "chunk", name)


def scan_file(lines: List[str]) -> List[Finding]:
    """Each image or figure chunk in a document's lines that has no alt text."""
    findings: List[Finding] = []
    fence: Optional[str] = None
    chunk: Optional[Tuple[int, str, Dict[str, str]]] = None  # (start, info, options)
    in_comment = False
    # A construct still open at the end of a line: an <img> tag, or the
    # attribute block of an image with empty brackets. Both may run across
    # lines, and a blank line ends either one.
    pending: Optional[_Pending] = None
    # Chunk options: the indent of option keys, and the last key, so that a
    # YAML block value (`#| fig-alt:` then indented `#|   - ...` lines) counts.
    key_indent: Optional[int] = None
    last_key: Optional[str] = None
    for i, raw in enumerate(lines):
        if fence is not None:
            m = mdmask.FENCE_RE.match(raw)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not m.group(2):
                fence = None
                if chunk is not None:
                    found = _chunk_finding(lines, chunk[0], i, chunk[1], chunk[2])
                    if found:
                        findings.append(found)
                    chunk = None
                continue
            if chunk is not None:
                cm = OPTION_LINE_RE.match(raw)
                if cm:
                    indent = len(cm.group(1))
                    om = OPTION_RE.match(raw)
                    if last_key is not None and key_indent is not None \
                            and indent > key_indent:
                        chunk[2][last_key] += " " + cm.group(2)
                    elif om:
                        key_indent, last_key = indent, _norm(om.group(1))
                        chunk[2][last_key] = om.group(2)
            continue
        text, in_comment = mdmask.mask_markdown_line(raw, in_comment)
        m = mdmask.FENCE_RE.match(text)
        if m:
            pending = None
            fence = m.group(1)
            info = raw[m.end(1):].strip()
            if info.startswith("{") and not info.startswith("{="):
                chunk = (i, info, {})
                key_indent = last_key = None
            continue
        holding = False
        if pending is not None:
            close = text.find(pending.closer)
            if not text.strip():
                pending = None
            elif close < 0:
                pending = pending._replace(text=pending.text + " " + text.strip())
                # Still read the line for images, so an unclosed tag cannot
                # hide one; only the tag scan waits for the closer.
                holding = True
            else:
                body = pending.text + " " + text[:close + 1].strip()
                has_alt = (ALT_ATTR_RE if pending.kind == "img-tag"
                           else FIG_ALT_ATTR_RE).search(body)
                if not has_alt and not _allowed(lines, pending.start):
                    findings.append(Finding(pending.start + 1, i + 1, pending.kind,
                                            pending.excerpt[:70]))
                pending = None
                text = " " * (close + 1) + text[close + 1:]
        if _allowed(lines, i):
            continue
        for im in IMAGE_RE.finditer(text):
            if im.group(1).strip():
                continue
            attrs = im.group(2) or ""
            if not attrs and not holding and text[im.end():].startswith("{"):
                pending = _Pending(i, "image", text[im.end():].strip(), "}",
                                   im.group(0))
                continue
            if not FIG_ALT_ATTR_RE.search(attrs):
                findings.append(Finding(i + 1, i + 1, "image", im.group(0)[:70]))
        if holding:
            continue
        for tag in IMG_TAG_RE.finditer(text):
            if not ALT_ATTR_RE.search(tag.group(0)):
                findings.append(Finding(i + 1, i + 1, "img-tag", tag.group(0)[:70]))
        unclosed = IMG_OPEN_RE.search(text)
        if unclosed:
            pending = _Pending(i, "img-tag", unclosed.group(0).strip(), ">",
                               unclosed.group(0).strip())
    return findings


def format_message(f: Finding) -> str:
    if f.kind == "image":
        what = (f"Image has empty alt text: write it inside the brackets, or add "
                f"fig-alt=\"...\" to its attribute block. Image: {f.excerpt}")
    elif f.kind == "img-tag":
        what = (f"<img> has no alt attribute: add alt=\"...\" (alt=\"\" only for a "
                f"decorative image). Tag: {f.excerpt}")
    else:
        what = (f"Figure chunk has no fig-alt: add #| fig-alt: \"...\" that says "
                f"what the figure shows, which the caption does not replace. "
                f"Chunk: {f.excerpt}")
    return (what + " (WCAG 2.1 SC 1.1.1; write it with ai-config's alt-text skill, "
            "or mark a decorative image with "
            "<!-- check-figure-alt-text: allow: <reason> -->.)")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: list,
              whole_tree: bool) -> Report:
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        out = diffscope.git_paths(["ls-files", "--", *globs])
        if out is None:
            return Report([], 0, 0, True)
        for rel in out:
            if rel and not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if text.strip() and text not in deleted}

    findings: List[Tuple[str, Finding]] = []
    files = lines = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        for f in scan_file(content):
            if keep is None or any(f.start <= n <= f.end for n in keep):
                findings.append((rel, f))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CFA_BASE_REF", "").strip()
    globs = os.environ.get("CFA_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CFA_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CFA_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CFA_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        if whole_tree:
            reason = "could not list the tracked files"
        elif base_ref:
            reason = f"could not diff against '{base_ref}'"
        else:
            reason = "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the figure alt-text check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every figure the corpus already carries)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"(scope: {scope}).")
    severity = "error" if fail else "warning"
    for rel, f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},line={f.start}::{format_message(f)}")
    if not report.findings:
        print("Every examined figure and image has alt text.")
        return 0
    print(f"\n{len(report.findings)} figure(s) or image(s) with no alt text.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
