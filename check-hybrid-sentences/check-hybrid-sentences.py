#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a hybrid sentence: one condition in words and another in math.

The lab's rule (Ezra, 2026-10-29; psw ``chapters/mathematical-writing.qmd``,
"Write each sentence in words or in math, not both"): a sentence is entirely in
words, where single inline expressions are fine, or entirely in math. A sentence
such as "The risk is zero if and only if $\P(f = g) = 1$." states its first
condition in words and its second as a relation between expressions. Write two
complete sentences instead: one in words and one displayed in math.

The check reads each prose paragraph, outside code fences, HTML comments and
paragraphs that contain a counter-example mark (the cross emoji). A ``$$`` display
counts as an inline span of the sentence it interrupts, even with blank lines around
it, so "A point at which the gradient exists and $$ ... = 0 $$ is a stationary
point" is one sentence (vcods#26). In each sentence it looks at the connectives
"if and only if", "iff", "and" and "or", and flags the sentence when

- the clause on one side of a connective starts (or ends) with a relation
  between expressions, inline or displayed (``=``, ``\neq``, ``<``, ``\le``, ``\subseteq``,
  ``\approx``, ``\iff`` and the like), and
- the clause on the other side holds three or more words and no such relation.

Two relations joined by a connective ("with $a = 1$ and $b = 2$") are all math and
are not flagged. The check is a heuristic: it fails by default, and
``<!-- hybrid-ok: reason -->`` in the paragraph exempts it.

A paragraph is checked when the diff adds a line in it, or always with
``HS_WHOLE_TREE=true``. No base-ref means the run is skipped.

Configuration (environment variables, set by the composite action):
  HS_BASE_REF      Git ref/SHA to diff against; empty and not whole-tree => skip.
  HS_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  HS_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  HS_FAIL          "false" => warning annotations only; default "true" (blocking).
  HS_WHOLE_TREE    "true" => check every paragraph in the tree.
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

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
_DEFAULT_FAIL = True

ADVICE = (
    "state the result in one sentence in words and again in one displayed "
    "formula, or add <!-- hybrid-ok: reason --> to the paragraph"
)

FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
DIV_RE = re.compile(r"^ {0,3}:{3,}")
ALLOW_RE = re.compile(r"<!--\s*hybrid-ok\b", re.IGNORECASE)
DISPLAY_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
DISPLAY_LABEL_RE = re.compile(r"(?<=\$\$)[ \t]*\{[^{}\n]*\}")
DISPLAY_CLOSERS_RE = re.compile(
    r"(?:\s*(?:\\end\{[A-Za-z*]+\}|\\ea\b|\\tag\*?\{[^{}]*\}))+\s*$")
DISPLAY_STOP_RE = re.compile(r"[.!?](?=\s|\\|$)")
# a line that carries on the sentence a display interrupted
CONTINUES_RE = re.compile(r"[a-z,;)\]]")
INLINE_RE = re.compile(r"(?<![\\$])\$(?!\$)((?:\\.|[^$\\])+?)\$")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
CONNECTIVE_RE = re.compile(r"^(?:if and only if|iff|and|or)$", re.IGNORECASE)
CONNECTIVES = ("if and only if", "iff", "and", "or")
# ``\in``, ``\mid`` and ``\to`` are left out: "$i \in S$", "$Y \mid X$" and
# "$f: A \to B$" name a thing in a sentence of words more often than they state a
# condition. A superscript or subscript, as in "$V^\perp$", is part of a
# name too.
RELATION_RE = re.compile(
    r"(?<![<>!:\\])=|(?<![\^_])(?<![\^_] )\\(?:neq?|leq?|geq?|lt|gt|"
    r"preceq|succeq|subseteq?|supseteq?|subset|supset|"
    r"approx|sim|propto|perp|equiv|iff|implies)(?![A-Za-z])|"
    r"(?<![\\-])[<>]")
# What a reader does not read as words: a bracketed citation and a web address.
# A bare "@key" stays, since it prints as a name.
UNREAD_RE = re.compile(
    r"\[[^][]*(?<![\w\\])@[^][]*\]|<?https?://[^\s<>()]*[^\s<>().,;:]>?")
BLANK = "\x01"
OPEN, CLOSE = "([{", ")]}"
MIN_WORDS = 3


class Finding(NamedTuple):
    path: str
    line: int
    message: str


def _open_sentence(cur: List[str]) -> bool:
    """True when the paragraph so far ends mid-sentence (no closing ``.!?:``)."""
    tail = mdmask.replace_comments(cur[-1], " ", bang=True).rstrip() if cur else ""
    return bool(tail) and tail[-1] not in ".!?:"


def _display_ends_sentence(cur: List[str]) -> bool:
    """True when the display that closes ``cur`` ends with ``.``, ``!`` or ``?``."""
    text = DISPLAY_LABEL_RE.sub("", "\n".join(cur)).rstrip()
    body = text[:-2].rstrip() if text.endswith("$$") else text
    closing = DISPLAY_CLOSERS_RE.search(body)
    if closing:
        body = body[:closing.start()].rstrip()
    return body[-1:] in (".", "!", "?")


def paragraphs(lines: List[str]) -> List[Tuple[int, int, str]]:
    """(first line index, last line index, text) of each prose paragraph.

    A sentence that runs into a ``$$`` display and out of it again is one
    paragraph, though blank lines set the display apart: the blank lines
    around a display are skipped when the text before it ends mid-sentence,
    and after it when the display has no closing ``.`` and the next line goes
    on in lowercase ("... exists and $$ ... $$ is a stationary point").
    """
    out: List[Tuple[int, int, str]] = []
    fence: Optional[Tuple[str, int]] = None
    cur: List[str] = []
    start = 0
    end = 0
    blank = False      # blank lines seen since the last line of ``cur``
    in_display = False
    after_display = False  # ``cur`` ends with a display's closing line

    def flush() -> None:
        nonlocal cur, after_display
        if cur:
            out.append((start, end, "\n".join(cur)))
        cur = []
        after_display = False

    for idx, raw in enumerate(lines):
        stripped = raw.strip()
        if in_display:
            cur.append(raw)
            end = idx
            if "$$" in stripped:
                in_display = False
                after_display = True
            continue
        m = FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            flush()
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        if not stripped:
            blank = True
            continue
        if DIV_RE.match(raw) or stripped.startswith(("#", "|")):
            flush()
            blank = False
            continue
        opens_display = stripped.startswith("$$")
        if blank and cur:
            joins = (_open_sentence(cur) if opens_display
                     else after_display and not _display_ends_sentence(cur)
                     and CONTINUES_RE.match(stripped) is not None)
            if joins:
                cur += [""] * (idx - end - 1)  # keep one entry per source line
            else:
                flush()
        blank = False
        if not cur:
            start = idx
        cur.append(raw)
        end = idx
        after_display = False
        if opens_display:
            if stripped.count("$$") >= 2:
                after_display = True
            else:
                in_display = True
    flush()
    return out


def top_level_relation(math: str) -> bool:
    """True when the math has a relation outside brackets and ``\\text``."""
    math = re.sub(r"\\(?:text|textrm|mathrm|operatorname)\{[^{}]*\}", " ", math)
    depth = 0
    flat: List[str] = []
    for i, c in enumerate(math):
        if i and math[i - 1] == "\\":
            # an escaped brace is a literal set or indicator brace: it still groups
            if c == "{":
                depth += 1
            elif c == "}":
                depth = max(0, depth - 1)
            flat.append(c if depth == 0 and c not in "{}" else " ")
            continue
        if c in OPEN:
            depth += 1
            flat.append(" ")
        elif c in CLOSE:
            depth = max(0, depth - 1)
            flat.append(" ")
        else:
            flat.append(c if depth == 0 else " ")
    # keep the backslash of a command so ``\in`` is not read as ``in``
    return bool(RELATION_RE.search("".join(flat)))


def tokens(sentence: str) -> List[str]:
    """Words, with each inline math span replaced by ``R`` (relation) or ``M``."""
    spans: List[str] = []

    def stash(m: "re.Match[str]") -> str:
        spans.append("R" if top_level_relation(m.group(1)) else "M")
        return f" \x00{len(spans) - 1}\x00 "

    masked = INLINE_RE.sub(stash, sentence)
    out: List[str] = []
    for tok in masked.split():
        m = re.fullmatch(r"\x00(\d+)\x00([.,;:)]*)", tok)
        if m:
            out.append(spans[int(m.group(1))])
            if m.group(2).startswith((",", ";", ":")):
                out.append(",")
            continue
        word = re.sub(r"[^\w',;:]|[\d_]", "", tok)
        if not word:
            continue
        trailing = word[-1] if word[-1] in ",;:" else ""
        core = word.rstrip(",;:").lower()
        if core:
            out.append("W:" + core)
        if trailing:
            out.append(",")
    return out


def connective_at(toks: List[str], i: int) -> int:
    """Length in tokens of a connective starting at ``i``, else 0."""
    for conn in CONNECTIVES:
        parts = conn.split()
        if [t[2:] if t.startswith("W:") else "" for t in toks[i:i + len(parts)]] == parts:
            return len(parts)
    return 0


def joiner_at(toks: List[str], i: int) -> int:
    """Length of a connective at ``i``, counting one comma just before it."""
    if toks[i:i + 1] == [","]:
        n = connective_at(toks, i + 1)
        return n + 1 if n else 0
    return connective_at(toks, i)


def segments(toks: List[str]) -> List[Tuple[int, int]]:
    """Token ranges between connectives and commas."""
    cuts: List[Tuple[int, int]] = []
    i, begin = 0, 0
    while i < len(toks):
        n = joiner_at(toks, i)
        if toks[i] == "," or n:
            cuts.append((begin, i))
            i += n or 1
            begin = i
        else:
            i += 1
    cuts.append((begin, len(toks)))
    return cuts


def words(seg: List[str]) -> int:
    return sum(1 for t in seg if t.startswith("W:"))


def hybrid(sentence: str) -> bool:
    toks = tokens(sentence)
    segs = segments(toks)
    for k in range(len(segs) - 1):
        left = toks[segs[k][0]:segs[k][1]]
        right = toks[segs[k + 1][0]:segs[k + 1][1]]
        end = segs[k][1]
        if not joiner_at(toks, end):
            continue
        if right[:1] == ["R"] and "R" not in left and words(left) >= MIN_WORDS:
            return True
        if left[-1:] == ["R"] and "R" not in right and words(right) >= MIN_WORDS:
            return True
    return False


def inline_display(m: "re.Match[str]") -> str:
    """A display as one inline span, so its relation counts as an inline one.

    A closing ``.``, ``!`` or ``?`` inside the display moves outside the span,
    where it ends the sentence. Its line breaks stay, after the span.
    """
    body = " ".join(m.group(1).split())
    # the display's last mark, before any closing \end{...}, \ea or \tag{...}
    closing = DISPLAY_CLOSERS_RE.search(body)
    last = body[:closing.start()].rstrip()[-1:] if closing else body[-1:]
    stop = last if last in (".", "!", "?") else ""
    # a mark inside the display ends no sentence of the surrounding prose
    body = DISPLAY_STOP_RE.sub(" ", body).strip().rstrip(",;")
    return kept_lines(m.group(0), f" ${body}${stop} " if body else " ")


def kept_lines(old: str, new: str) -> str:
    """``new``, with as many line breaks after it as ``old`` holds."""
    return new + "\n" * old.count("\n")


def sentences(prose: str) -> List[Tuple[int, str, str]]:
    """``(start, text, words)`` of each sentence.

    ``words`` is the text with each part a reader does not read as words blanked,
    so a period inside a citation ends no sentence.
    """
    words = UNREAD_RE.sub(lambda m: re.sub(r"[^\n]", BLANK, m.group(0)), prose)
    ends = [(m.start(), m.end()) for m in SENTENCE_RE.finditer(words)]
    starts = [0] + [after for _before, after in ends]
    stops = [before for before, _after in ends] + [len(prose)]
    return [(i, prose[i:j], words[i:j]) for i, j in zip(starts, stops)]


def check_file(path: str, lines: List[str],
               touched: Optional[Set[int]]) -> List[Finding]:
    findings: List[Finding] = []
    for first, last, text in paragraphs(lines):
        if touched is not None and not any(n + 1 in touched
                                           for n in range(first, last + 1)):
            continue
        if ALLOW_RE.search(text) or "\u274c" in text:
            continue
        prose = mdmask.replace_comments(
            DISPLAY_RE.sub(inline_display, DISPLAY_LABEL_RE.sub("", text)),
            lambda comment: kept_lines(comment, " "), bang=True)
        for start, sentence, words_only in sentences(prose):
            if hybrid(words_only):
                shown = " ".join(sentence.split())
                start += len(sentence) - len(sentence.lstrip())
                line = first + 1 + prose.count("\n", 0, start)
                findings.append(Finding(path, line,
                    f"hybrid sentence (heuristic): one condition is in words and "
                    f"another in math: \"{shown[:120]}\". A sentence is entirely in "
                    f"words or entirely in math. Fix: {ADVICE}"))
    return findings


# -- Git plumbing ------------------------------------------------------------

def added_nonblank(diff: str) -> Dict[str, Set[int]]:
    """Added, non-blank line numbers per path, leaving out moved lines.

    A line whose text the diff also deletes, or whose only change is to its
    links (``diffscope.DeletedTexts``), is moved rather than new, so a page
    split that repoints links does not reflag the paragraphs around it.
    """
    added, deleted = diffscope.parse_diff(diff)
    return {path: {n for n, text in lines.items()
                   if text.strip() and text not in deleted}
            for path, lines in added.items()}


class Report(NamedTuple):
    findings: List[Finding]
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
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
        touched = added_nonblank(diff)
    findings: List[Finding] = []
    for rel in names:
        if touched is not None and not touched.get(rel):
            continue
        content = diffscope.read_lines(rel)
        if content is not None:
            findings.extend(check_file(rel, content,
                                       None if touched is None else touched[rel]))
    return Report(sorted(findings), False)



def main() -> int:
    base_ref = os.environ.get("HS_BASE_REF", "").strip()
    globs = os.environ.get("HS_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("HS_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("HS_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("HS_WHOLE_TREE", False)
    report = run_check(base_ref, globs, ignores, whole_tree)
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the hybrid-sentences "
              f"check for this run ({reason}; not falling back to a whole-tree scan).")
        return 0
    for f in report.findings:
        print(f"::{'error' if fail else 'warning'} file={diffscope.escape_property(f.path)},line={f.line}::{f.message}")
    if not report.findings:
        print("No touched paragraph holds a sentence that mixes words and math conditions.")
        return 0
    print(f"\n{len(report.findings)} hybrid sentence(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
