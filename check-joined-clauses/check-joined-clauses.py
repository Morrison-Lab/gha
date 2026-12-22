#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a sentence that joins separate statements with a semicolon.

The lab's rule (Ezra, 2026-12-11): a sentence that states two separate facts
is two sentences, or, when the facts are parallel items, a bullet list.
The motivating sentence, from Morrison-Lab/csci201's home page, was
"The lecture notes are on separate sites, which the Lecture Notes menu links;
Where CSCI 201 Fits shows which topics each site covers."
A reader scanning the page finds two facts faster as two bullets.

Whether two statements are separate needs a reader, so the check flags the
mark that most often joins them: a semicolon outside brackets, with three or
more words on each side of it, in a prose sentence or list item.
A semicolon list (``a, b; c, d; and e``) is flagged too, since its items
belong in a bullet list.
The judgment is the writer's and the reviewer's: the reference page gives
both instructions, and ``<!-- joined-ok: reason -->`` in the paragraph
exempts a sentence whose clauses are one fact.

The check skips code fences and spans, display and inline math, HTML comments,
YAML front matter, headings, tables, link targets, attribute blocks,
shortcodes, HTML entities, and a paragraph with a counter-example mark
(the cross emoji).

A paragraph or list item is checked when the diff adds a line in it,
or always with ``CJC_WHOLE_TREE=true``.
No base-ref means the run is skipped.

Configuration (environment variables, set by the composite action):
  CJC_BASE_REF      Git ref/SHA to diff against; empty and not whole-tree => skip.
  CJC_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CJC_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CJC_FAIL          "true" => error annotations and a failing exit;
                    default "false" (warn-only).
  CJC_WHOLE_TREE    "true" => check every paragraph in the tree.
  CJC_MIN_WORDS     Words needed on each side of the semicolon (default 3).
"""

import os
import re
import sys
from typing import Callable, Dict, List, NamedTuple, Optional, Set, Tuple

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
_DEFAULT_FAIL = False
_DEFAULT_MIN_WORDS = 3

ADVICE = (
    "if the clauses state separate facts, split them into separate sentences, "
    "or into a bullet list introduced by a sentence ending in a colon when they "
    "are parallel; if they are one fact, add <!-- joined-ok: reason --> to the "
    "paragraph"
)

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}:{3,}")
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)]|\([a-z0-9]+\))\s+")
ALLOW_RE = re.compile(r"<!--\s*joined-ok\b", re.IGNORECASE)
DISPLAY_RE = re.compile(r"\$\$.+?\$\$", re.DOTALL)
# Pandoc's rule: the opening $ is not followed by a space, and the closing $
# is not preceded by a space or followed by a digit, so "$5; ... $10" is prose.
INLINE_RE = re.compile(r"(?<![\\$])\$(?![$\s])((?:\\.|[^$\\])*?(?:\\.|[^$\\\s]))\$(?!\d)")
LINK_TARGET_RE = re.compile(r"\]\([^()\s]*(?:\([^()]*\)[^()\s]*)*(?:\s+\"[^\"]*\")?\)")
ATTR_RE = re.compile(r"\{[#.][^{}]*\}")
SHORTCODE_RE = re.compile(r"\{\{<.*?>\}\}", re.DOTALL)
ENTITY_RE = re.compile(r"&#?\w+;")
URL_RE = re.compile(r"<?https?://\S+")
# A quotation is someone else's sentence: its semicolons are not the writer's.
QUOTE_RE = re.compile("\"[^\"\\n]*\"|\u201c[^\u201d]*\u201d")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9*_\[`$(\"'])")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")
OPEN, CLOSE = "([{", ")]}"


class Finding(NamedTuple):
    path: str
    line: int
    message: str


def front_matter_end(lines: List[str]) -> int:
    """Index of the first line after YAML front matter (0 when there is none)."""
    if not lines or lines[0].strip() != "---":
        return 0
    for idx in range(1, len(lines)):
        if lines[idx].strip() in ("---", "..."):
            return idx + 1
    return 0


def units(lines: List[str]) -> List[Tuple[int, int, str]]:
    """(first index, last index, text) of each prose paragraph or list item."""
    out: List[Tuple[int, int, str]] = []
    fence: Optional[Tuple[str, int]] = None
    in_display = False
    cur: List[str] = []
    start = 0

    def flush(end: int) -> None:
        nonlocal cur
        if cur:
            out.append((start, end, "\n".join(cur)))
        cur = []

    in_comment = False
    for idx in range(front_matter_end(lines), len(lines)):
        raw = lines[idx]
        m = FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        # An HTML comment that spans lines (outtakes, notes to editors) is not
        # prose; one that opens and closes on a line is masked later.
        if in_comment:
            closed = raw.find("-->")
            if closed < 0:
                continue
            in_comment = False
            raw = raw[closed + 3:]
            if not raw.strip():
                continue
        elif m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            flush(idx - 1)
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        spanless = mdmask.mask_code_spans(raw)
        opened = spanless.rfind("<!--")
        if opened >= 0 and "-->" not in spanless[opened:]:
            in_comment = True
            # An allow comment that a later line closes still exempts the unit.
            if not ALLOW_RE.search(raw[opened:]):
                raw = raw[:opened]
                spanless = spanless[:opened]
            if not raw.strip():
                flush(idx - 1)
                continue
        stripped = raw.strip()
        # Display math cannot hold a blank line, so a blank line ends it;
        # an unbalanced $$ then cannot hide the rest of the file.
        if in_display and not stripped:
            in_display = False
        if spanless.count("$$") % 2 == 1:
            in_display = not in_display
        if in_display or "$$" in spanless:
            if LIST_ITEM_RE.match(raw):
                flush(idx - 1)
            if not cur:
                start = idx
            cur.append(raw)
            continue
        # A blockquote quotes someone else's words, so its semicolons are theirs.
        if not stripped or DIV_RE.match(raw) or stripped.startswith(("#", "|", ">")):
            flush(idx - 1)
            continue
        if LIST_ITEM_RE.match(raw):
            flush(idx - 1)
        if not cur:
            start = idx
        cur.append(raw)
    flush(len(lines) - 1)
    return out


def mask(text: str) -> str:
    """The prose of ``text``, with everything that is not prose blanked."""
    text = mdmask.replace_comments(text, " ", bang=True)
    text = mdmask.PARAGRAPH_CODE_SPAN_RE.sub(" C ", text)
    text = DISPLAY_RE.sub(" M ", text)
    text = INLINE_RE.sub(" M ", text)
    text = SHORTCODE_RE.sub(" ", text)
    text = LINK_TARGET_RE.sub("]", text)
    text = ATTR_RE.sub(" ", text)
    text = URL_RE.sub(" ", text)
    text = ENTITY_RE.sub(" ", text)
    text = QUOTE_RE.sub(" Q ", text)
    text = LIST_ITEM_RE.sub("", text, count=1)
    return " ".join(text.split())


def clauses(sentence: str) -> List[str]:
    """The parts of ``sentence`` between semicolons outside brackets."""
    parts: List[str] = []
    depth = 0
    begin = 0
    for i, c in enumerate(sentence):
        if c in OPEN:
            depth += 1
        elif c in CLOSE:
            depth = max(0, depth - 1)
        elif c == ";" and depth == 0:
            parts.append(sentence[begin:i])
            begin = i + 1
    parts.append(sentence[begin:])
    return parts


def joined(sentence: str, min_words: int = _DEFAULT_MIN_WORDS) -> bool:
    """True when two neighbouring semicolon parts each hold ``min_words`` words."""
    counts = [len(WORD_RE.findall(p)) for p in clauses(sentence)]
    return any(a >= min_words and b >= min_words
               for a, b in zip(counts, counts[1:]))


def semicolon_line(lines: List[str], first: int, last: int, sentence: str) -> int:
    """1-based number of the unit line that holds the sentence's semicolon.

    The annotation goes on that line, not the unit's first, so in a file with
    one sentence per line it marks the line the writer has to change.
    The line is found by the last word before the first joining semicolon;
    with no match the unit's first line is used.
    """
    left = clauses(sentence)[0]
    words = WORD_RE.findall(left)
    if words:
        tail = re.compile(re.escape(words[-1]) + r"\W*;")
        for idx in range(first, last + 1):
            if tail.search(mask(lines[idx])):
                return idx + 1
    return first + 1


def check_file(path: str, lines: List[str], touched: Optional[Set[int]],
               min_words: int = _DEFAULT_MIN_WORDS) -> List[Finding]:
    findings: List[Finding] = []
    for first, last, text in units(lines):
        if touched is not None and not any(n + 1 in touched
                                           for n in range(first, last + 1)):
            continue
        if ALLOW_RE.search(text) or "❌" in text:
            continue
        for sentence in SENTENCE_RE.split(mask(text)):
            if joined(sentence, min_words):
                findings.append(Finding(path, semicolon_line(lines, first, last, sentence),
                    f"joined clauses (heuristic): a semicolon joins two "
                    f"statements in \"{sentence[:140]}\". Fix: {ADVICE}"))
    return findings


# -- Git plumbing ------------------------------------------------------------

def added_lines(diff: str) -> Dict[str, Set[int]]:
    """Added, non-blank line numbers per path, moved lines excluded."""
    added, deleted = diffscope.parse_diff(diff)
    return {path: {n for n, text in lines.items()
                   if text.strip() and text not in deleted}
            for path, lines in added.items()}


class Report(NamedTuple):
    findings: List[Finding]
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, min_words: int = _DEFAULT_MIN_WORDS,
              check: Optional[Callable[..., List[Finding]]] = None) -> Report:
    """Check the tracked pages; ``check`` replaces ``check_file``.

    ``check-back-references`` loads this script and passes its own ``check``,
    called as ``check(path, lines, touched)``.
    """
    if check is None:
        def check(path: str, lines: List[str], touched: Optional[Set[int]]) -> List[Finding]:
            return check_file(path, lines, touched, min_words)
    paths = diffscope.git_paths(["ls-files", "--", *globs])
    if paths is None:
        return Report([], True)
    names = [r for r in paths if not diffscope.ignored(r, ignores)]
    touched: Optional[Dict[str, Set[int]]] = None
    if not whole_tree:
        if not base_ref:
            return Report([], True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  "--src-prefix=a/", "--dst-prefix=b/",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], True)
        touched = added_lines(diff)
    findings: List[Finding] = []
    for rel in names:
        if touched is not None and not touched.get(rel):
            continue
        content = diffscope.read_lines(rel)
        if content is not None:
            findings.extend(check(rel, content, None if touched is None else touched[rel]))
    return Report(sorted(findings), False)


def main() -> int:
    base_ref = os.environ.get("CJC_BASE_REF", "").strip()
    globs = os.environ.get("CJC_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CJC_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CJC_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CJC_WHOLE_TREE", False)
    try:
        min_words = int(os.environ.get("CJC_MIN_WORDS", "") or _DEFAULT_MIN_WORDS)
    except ValueError:
        print("::error::CJC_MIN_WORDS must be a whole number.")
        return 2
    report = run_check(base_ref, globs, ignores, whole_tree, min_words)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the joined-clauses "
              f"check for this run ({reason}; not falling back to a whole-tree scan).")
        return 0
    for f in report.findings:
        print(f"::{'error' if fail else 'warning'} file={diffscope.escape_property(f.path)},line={f.line}::{f.message}")
    if not report.findings:
        print("No touched sentence joins two statements with a semicolon.")
        return 0
    print(f"\n{len(report.findings)} sentence(s) join statements with a semicolon.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
