#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a PR that removes prose which reappears nowhere in the PR.

The lab's rule (Ezra, 2026-11-09, review of Morrison-Lab/lds#2032; gha#1791):
content is moved, never deleted. A removed sentence must show up again among
the lines the PR adds, in any file (a move to another file, an outtakes
subfile, or a reworded version), or the PR must say that the removal is
intended.

How a removed sentence is matched. Lines are normalized (markup, math,
punctuation and case dropped, whitespace collapsed) and cut into sentences, so
a reflow or a change of semantic line breaks does not count as a removal. A
removed sentence passes when at least ``RCO_MIN_OVERLAP`` (default 0.6) of its
word trigrams occur among the trigrams of the added lines, so a lightly
reworded sentence passes while a deleted one does not. Sentences shorter than
``RCO_MIN_WORDS`` (default 5) words, headings, code, YAML, includes, tables
and display math are not examined.

Opt-outs (a removal that is deliberate):
  * ``removed-content-ok: reason`` anywhere in the PR body (``RCO_PR_BODY``)
    or in an added line (typically an HTML comment), for the whole PR. It does
    not cover a dropped cross-reference, described next.
  * A deleted file whose path or file name the PR body names is exempt.

Dropped cross-references (gha#2132). A sentence that stays but loses a link is
flagged too: Ezra's rule (2026-11-19) is that a forward reference is better
than no link at all. A removed sentence that some added sentence matches, by the
same overlap, must keep each numbered or ``sec-`` id it linked to (``@def-x``, ``@site:def-x``,
``[text](page.qmd#def-x)``) somewhere among the added lines. The same words
linked to another target are a new target, not a dropped link, and an id whose
own div, label or anchor the PR removes is not asked for. To drop a link on
purpose, write ``dropped-crossref-ok: reason`` in the PR body or in an HTML
comment on an added line.

Definition links sent outside the lab (gha#3437). When the words that linked to
a ``def-`` id link to a page outside the lab's sites instead, such as a
Wiktionary entry, that is its own finding, and no marker excuses it. Ezra,
2027-01-01: "don't use external links to avoid loops; solve them properly".

Dropped formulas (gha#2841). A formula in a code comment or a plot label, such as
``H(t) = -log(S(t))``, must still be in some comment or label of the changed
files after the change, whatever its letters (dropped_formulas.py). To drop one
on purpose, write ``dropped-formula-ok: reason`` in the same places.

Lost ids and code (gha#1211). An id that a div, heading, equation or chunk label
set, a top-level R, Python or Julia function, and a deleted code file must each
still be somewhere in the tree after the change (lost_items.py). Naming the item
in the PR body exempts it, and ``removed-content-ok: reason`` exempts them all.

Diff-scoped: with no base ref the check skips rather than examining history.

Configuration (environment variables, set by the composite action):
  RCO_BASE_REF     Git ref/SHA to diff against. Empty => skip.
  RCO_GLOBS        Space-separated git pathspecs (default: '*.qmd *.md').
  RCO_PATHS_IGNORE  Comma/newline-separated glob patterns of files to
                    skip, matched against the repo-relative path.
  RCO_FAIL         "true" (default) => exit 1 on a finding; "false" => warnings.
  RCO_PR_BODY      The pull request body from the event, searched for the
                   opt-out marker. With PR_BODY_TOKEN set, the current body
                   is read from the API instead (check-common/prbody.py).
  RCO_MIN_OVERLAP  Trigram overlap that counts as present (default 0.6).
  RCO_MIN_WORDS    Fewest words of an examined sentence (default 5).
  RCO_CROSSREFS    "false" => do not look for dropped cross-references, nor for
                   definition links sent outside the lab
                   (default "true").
  RCO_FORMULAS     "false" => do not look for dropped formulas (default "true").
  RCO_IDS          "false" => do not look for lost ids (default "true").
  RCO_CODE         "false" => do not look for lost functions and code files
                   (default "true").
  RCO_CODE_GLOBS   Space-separated git pathspecs of code files
                   (default: '*.R *.r *.py *.jl').
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, os.pardir, "check-common"), HERE]
import diffscope  # noqa: E402
import dropped_formulas  # noqa: E402
import lost_items  # noqa: E402
import mdmask  # noqa: E402
import outside_links  # noqa: E402
import prbody  # noqa: E402

DEFAULT_GLOBS = "*.qmd *.md"
ADVICE = ("move the content (to a subfile, another page, or an outtakes file) "
          "or write 'removed-content-ok: reason' in the PR body and re-run "
          "(in a private repository, in an HTML comment on an added line)")

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
OK_RE = re.compile(r"removed-content-ok:", re.I)
# In a file the marker counts only as an HTML comment, so prose that documents
# it (this check's own pages) does not silence the check.
ADDED_OK_RE = re.compile(r"<!--\s*removed-content-ok:", re.I)
SKIP_LINE_RE = re.compile(
    r"^\s*(?::::*|```|~~~|\{\{<|#\||<!--|\||---+\s*$|#{1,6}\s|\$\$|!\[|\[\^)")
MATH_RE = re.compile(r"\$\$.*?\$\$|\$[^$\n]+\$")
LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
MARKUP_RE = re.compile(r"[*_`~]|\{[^}]*\}|<[^>]+>|@[\w-]+|\[@[^\]]*\]")
XREF_ADVICE = ("keep the link, saying that it points ahead if it does, or write "
               "'dropped-crossref-ok: reason' in the PR body or in an HTML "
               "comment on an added line")
OUTSIDE_ADVICE = ("link the lab's definition of the sense that the sentence uses, "
                  "or write one on the earlier site. If two definitions depend on "
                  "each other, reword the earlier one so that it does not use the "
                  "later one. 'dropped-crossref-ok:' does not excuse this")
XREF_OK_RE = re.compile(r"dropped-crossref-ok:[ \t]*(?!-->)\S", re.I)
FORMULA_ADVICE = ("put the formula back beside the words, or write "
                  "'dropped-formula-ok: reason' in the PR body or in an HTML "
                  "comment on an added line")
FORMULA_OK_RE = re.compile(r"dropped-formula-ok:[ \t]*(?!-->)\S", re.I)
ADDED_FORMULA_OK_RE = re.compile(r"<!--\s*dropped-formula-ok:[ \t]*(?!-->)\S", re.I)
ADDED_XREF_OK_RE = re.compile(r"<!--\s*dropped-crossref-ok:[ \t]*(?!-->)\S", re.I)
LOST_ADVICE = {
    "id": "A link to it from another page or site breaks. Fix: keep the id where its content went",
    "function": "Fix: move it to another file",
    "file": "Fix: move its content to another file",
}
# The ids asked for are those Quarto numbers, and section ids. Quarto also reads
# a capital first letter, as in `@Fig-x`.
XREF_ID = (r"((?:[Dd]ef|[Tt]hm|[Ll]em|[Cc]or|[Pp]rp|[Cc]nj|[Ee]xm|[Ee]xr|[Ss]ol|[Rr]em|[Pp]rf"
           r"|[Ff]ig|[Tt]bl|[Ee]q|[Ss]ec|[Aa]lg|[Ll]st|[Dd]at)-[\w-]*\w)")
XREF_RE = re.compile(
    rf"(?<![\w@.])@(?:[a-z][\w-]*:)?{XREF_ID}"
    r"|\[((?:[^\[\]]|\[[^\[\]]*\]){0,300})\]"
    rf"\((?:[^()\s#]|\([^()\s]*\))*(?:#|@(?:[a-z][\w-]*:)?){XREF_ID}[^()]*\)")
# Where an id is set: `{#def-x}`, a chunk label in an option or the header, or `id="def-x"`.
TARGET_RE = re.compile(
    rf"\{{[^{{}}]*#{XREF_ID}|\|\s*label:\s*[\"']?{XREF_ID}"
    rf"|^\s*`{{3,}}\s*\{{[^{{}}]*?\b{XREF_ID}|\bid=[\"']{XREF_ID}")
LIST_ITEM_RE = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
SENT_RE = re.compile(r"(?<=[.!?])\s+")


class Removed(NamedTuple):
    path: str
    line: int
    text: str


def normalize(text: str) -> List[str]:
    """Lower-case word tokens of ``text`` with markup, links' targets and math dropped."""
    text = MATH_RE.sub(" ", text)
    text = LINK_RE.sub(r"\1", text)
    text = MARKUP_RE.sub(" ", text)
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower())


def trigrams(words: List[str]) -> Set[Tuple[str, ...]]:
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


def parse_diff(diff: str) -> Tuple[List[Removed], List[str], Dict[str, bool]]:
    """Removed lines (with old numbers), added lines, and deleted-file flags."""
    removed: List[Removed] = []
    added: List[str] = []
    deleted: Dict[str, bool] = {}
    old_path: Optional[str] = None
    old_no = old_left = new_left = 0
    for line in diff.splitlines():
        # A hunk's own line counts say how many lines are content, so a removed
        # line starting "-- " or an added one starting "++ " is not a header.
        if old_left > 0 and line.startswith("-"):
            old_left -= 1
            removed.append(Removed(old_path or "", old_no, line[1:]))
            old_no += 1
        elif new_left > 0 and line.startswith("+"):
            new_left -= 1
            added.append(line[1:])
        elif line.startswith("--- "):
            # git quotes a name holding '"', a backslash or a tab (gha#1923).
            target = diffscope.unquote_git_path(line[4:].rstrip("\t"))
            old_path = None if target == "/dev/null" else target.removeprefix("a/")
        elif line.startswith("+++ "):
            if line[4:].rstrip("\t") == "/dev/null" and old_path:
                deleted[old_path] = True
        elif (m := HUNK_RE.match(line)):
            old_no = int(m.group(1))
            old_left = int(m.group(2) if m.group(2) is not None else 1)
            new_left = int(m.group(4) if m.group(4) is not None else 1)
    return removed, added, deleted


def non_prose_lines(text: str) -> Set[int]:
    """1-based numbers of the lines inside fenced code or YAML front matter."""
    lines = text.splitlines()
    skip: Set[int] = set()
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                skip.update(range(1, i + 2))
                start = i + 1
                break
    fence = ""
    for i in range(start, len(lines)):
        m = re.match(r"^\s*(`{3,}|~{3,})", lines[i])
        if fence:
            skip.add(i + 1)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = ""
        elif m:
            fence = m.group(1)
            skip.add(i + 1)
    return skip


def sentences_of(removed: List[Removed], min_words: int
                 ) -> List[Tuple[str, int, str, List[str]]]:
    """(path, first line, snippet, words) for each examined removed sentence.

    Consecutive removed lines of one file are joined before splitting, so a
    sentence broken across lines is examined whole.
    """
    out: List[Tuple[str, int, str, List[str]]] = []
    run: List[Removed] = []

    def flush() -> None:
        if not run:
            return
        text = "\n".join(r.text.strip() for r in run)
        for sent in SENT_RE.split(text):
            words = normalize(sent)
            if sum(1 for w in words if w.isalpha() and len(w) > 1) >= min_words:
                out.append((run[0].path, run[0].line, sent.strip(), words))
        run.clear()

    for item in removed:
        if SKIP_LINE_RE.match(item.text) or not item.text.strip():
            flush()
            continue
        if run and (item.path != run[-1].path or item.line != run[-1].line + 1):
            flush()
        run.append(item)
    flush()
    return out


def missing(removed: List[Removed], added: List[str], min_overlap: float,
            min_words: int) -> List[Tuple[str, int, str]]:
    """Removed sentences whose trigrams are not found among the added lines."""
    # Join with newlines, not spaces: inline math cannot cross a line break,
    # so a "$" on one added line must not pair with a "$" on another and blank
    # out every word between them.
    # The added lines hold code too, where a bare "<" or "{" (an R "<-") would
    # still pair with a ">" or "}" many lines on. So text counts as present
    # when it is found in the joined lines or in the lines read one at a time
    # (gha#2525).
    pool = trigrams(normalize("\n".join(a.strip() for a in added)))
    pool |= trigrams([word for a in added for word in normalize(a)])
    found: List[Tuple[str, int, str]] = []
    for path, line, snippet, words in sentences_of(removed, min_words):
        grams = trigrams(words)
        if not grams:
            continue
        if len(grams & pool) / len(grams) < min_overlap:
            found.append((path, line, snippet))
    return found


def crossrefs(text: str) -> Dict[str, str]:
    """Each id a text links to, with its link text ('' for an ``@id`` citation)."""
    found: Dict[str, str] = {}
    for m in XREF_RE.finditer(text):
        ident = m.group(1) or m.group(3)
        words = " ".join(normalize(m.group(2) or "")) or (m.group(2) or "").strip()
        found.setdefault(ident[0].lower() + ident[1:], words)
    return found


def targets(lines: List[str]) -> Set[str]:
    """The ids that divs, headings, equations, anchors and chunk labels set."""
    return {next(filter(None, m.groups())) for line in lines for m in TARGET_RE.finditer(line)}


def added_sentences(added: List[str]) -> List[Tuple[Set[Tuple[str, ...]], str]]:
    """The word trigrams and the text of each added sentence or list item."""
    prose = "\n".join("" if SKIP_LINE_RE.match(a) else LIST_ITEM_RE.sub("\n\n", a.strip())
                      for a in added)
    return [(trigrams(normalize(sent)), sent)
            for part in re.split(r"\n{2,}", prose)
            for sent in SENT_RE.split(part) if sent.strip()]


def is_retargeted(lost: str, before: Dict[str, str], near: List[Dict[str, str]]) -> bool:
    """Whether a lost link's words now point elsewhere. A lost citation has no
    words, so another citation, or a link to the same kind of id, replaces it."""
    kind, text = lost.split("-")[0], before[lost]
    return any(f" {text} " in f" {words} " if text else not words or ident.split("-")[0] == kind
               for links in near for ident, words in links.items() if ident not in before)


def dropped_crossrefs(removed: List[Removed], added: List[str], gone: Set[str],
                      min_overlap: float, min_words: int) -> List[Tuple[str, int, str, str]]:
    """(path, line, snippet, id) of each link lost from a sentence that stays."""
    added = mdmask.replace_comments("\n".join(added)).split("\n")
    kept = set(crossrefs("\n".join(added))) | gone
    sentences = None
    found: List[Tuple[str, int, str, str]] = []
    for path, line, snippet, words in sentences_of(removed, min_words):
        before = crossrefs(snippet)
        lost = [i for i in before if i not in kept]
        grams = trigrams(words)
        if not lost or not grams:
            continue
        sentences = sentences or added_sentences(added)
        shared = [(len(grams & s) / len(grams), sent) for s, sent in sentences if grams & s]
        if max((overlap for overlap, _ in shared), default=0) < min_overlap:
            continue
        near = [crossrefs(sent) for _, sent in shared]
        found.extend((path, line, snippet, i) for i in lost
                     if not is_retargeted(i, before, near))
    return found


def sent_outside(removed: List[Removed], added: List[str], gone: Set[str], min_overlap: float,
                 min_words: int) -> List[Tuple[str, int, str, str, str]]:
    """(path, line, snippet, id, address) of each definition link whose words, in
    a sentence that stays, now link to a page outside the lab's sites."""
    added = mdmask.replace_comments("\n".join(added)).split("\n")
    sentences = [(grams, outside_links.outside_links(sent, normalize))
                 for grams, sent in added_sentences(added)]
    found: List[Tuple[str, int, str, str, str]] = []
    for path, line, snippet, words in sentences_of(removed, min_words):
        grams = trigrams(words)
        linked = {i: w for i, w in crossrefs(snippet).items()
                  if i.startswith("def-") and w and i not in gone}
        if not linked or not grams:
            continue
        already = outside_links.outside_links(snippet, normalize).items()
        now = {w: url for s, links in sentences if len(grams & s) / len(grams) >= min_overlap
               for w, url in links.items() if (w, url) not in already}
        found.extend((path, line, snippet, ident, url) for ident, w in linked.items()
                     for url in [outside_links.replacement(w, now)] if url)
    return found


def names_it(name: str, body: str) -> bool:
    """Whether the PR body holds ``name`` as a whole word."""
    return bool(re.search(r"(?<![\w./-])" + re.escape(name) + r"(?![\w-])", body))


def exempt_deleted(path: str, body: str) -> bool:
    """Whether the PR body names the deleted file (by path or file name)."""
    return any(names_it(n, body) for n in (path, os.path.basename(path)))


def shorten(text: str) -> str:
    """One line of at most 100 characters, for an annotation."""
    text = " ".join(text.split())
    return text if len(text) <= 100 else text[:97] + "..."


def _number(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


def merge_base(base_ref: str) -> Optional[str]:
    """The merge base of ``base_ref`` and HEAD, or None when it cannot be found."""
    out = diffscope.run_git(["merge-base", base_ref, "HEAD"]) if base_ref else None
    return out.strip() if out and out.strip() else None


def diff_since(base: str, globs: List[str]) -> Optional[str]:
    """``git diff -U0`` of the PR's changes since ``base``."""
    return diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff", "-M",
                 base, "HEAD", "--", *globs])


def lost_formulas(removed: List[Removed], base: str,
                  globs: List[str]) -> List[Tuple[str, int, str]]:
    """(path, line, formula) of each formula that leaves the changed files' code."""
    lines: Dict[str, Set[int]] = {}
    for item in removed:
        lines.setdefault(item.path, set()).add(item.line)
    before = [(path, line, formula) for path, numbers in lines.items()
              for line, formula in dropped_formulas.formulas(
                  diffscope.run_git(["show", f"{base}:{path}"]) or "")
              if line in numbers]
    if not before:
        return []
    changed = diffscope.git_paths(["diff", "--name-only", "--diff-filter=d", base,
                                   "HEAD", "--", *globs]) or []
    after = [formula for path in changed for _, formula in dropped_formulas.formulas(
        diffscope.run_git(["show", f"HEAD:{path}"]) or "")]
    lost = set(dropped_formulas.dropped({f for *_, f in before}, after))
    return [item for item in before if item[2] in lost]


def code_and_yaml(removed: List[Removed], base: str) -> Dict[str, Set[int]]:
    """Per path, the lines that sat inside fenced code or YAML front matter."""
    skips: Dict[str, Set[int]] = {}
    for path in {r.path for r in removed}:
        old = diffscope.run_git(["show", f"{base}:{path}"])
        skips[path] = non_prose_lines(old) if old else set()
    return skips


def examined(diff: str, body: str, ignores: List) -> Tuple[List[Removed], List[str], Dict[str, bool]]:
    """``parse_diff`` without the ignored files and the deleted ones that the PR body names."""
    removed, added, deleted = parse_diff(diff)
    deleted = {p: True for p in deleted if not diffscope.ignored(p, ignores)}
    named = {p for p in deleted if exempt_deleted(p, body)}
    removed = [r for r in removed if r.path not in named and not diffscope.ignored(r.path, ignores)]
    return removed, added, {p: True for p in deleted if p not in named}


def lost_code(base: str, body: str, ignores: List) -> List[lost_items.Lost]:
    """The functions and code files that the PR drops."""
    globs = os.environ.get("RCO_CODE_GLOBS", "").split() or lost_items.DEFAULT_CODE_GLOBS.split()
    removed, _, deleted = examined(diff_since(base, globs) or "", body, ignores)
    return lost_items.lost_code(removed, deleted, globs)


def main() -> int:
    base_ref = os.environ.get("RCO_BASE_REF", "").strip()
    globs = os.environ.get("RCO_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    fail = diffscope.env_flag("RCO_FAIL", True)
    body = prbody.current_body(os.environ.get("RCO_PR_BODY", ""))
    base = merge_base(base_ref)
    diff = diff_since(base, globs) if base else None
    if diff is None or base is None:
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the removed-content check for this run "
              f"({'could not diff against ' + repr(base_ref) if base_ref else 'no base-ref given'}).")
        return 0
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("RCO_PATHS_IGNORE", "")))
    every, _, _ = parse_diff(diff)
    removed, added, _ = examined(diff, body, ignores)
    removal_ok = bool(OK_RE.search(body)) or any(ADDED_OK_RE.search(a) for a in added)
    links_on = diffscope.env_flag("RCO_CROSSREFS", True)
    crossrefs_on = (links_on and not XREF_OK_RE.search(body)
                    and not any(ADDED_XREF_OK_RE.search(a) for a in added))
    if removal_ok:
        print(f"removed-content-ok marker found; {len(removed)} removed line(s) "
              "not examined for missing text.")
    formulas_on = (diffscope.env_flag("RCO_FORMULAS", True) and not FORMULA_OK_RE.search(body)
                   and not any(ADDED_FORMULA_OK_RE.search(a) for a in added))
    if removal_ok and not links_on and not formulas_on:
        return 0
    gone = targets([r.text for r in every]) - targets(added)
    lost = lost_formulas(removed, base, globs) if formulas_on else []
    fenced = code_and_yaml(removed, base)
    items: List[lost_items.Lost] = []
    if not removal_ok and diffscope.env_flag("RCO_IDS", True):
        items += lost_items.lost_ids(removed, targets, fenced)
    if not removal_ok and diffscope.env_flag("RCO_CODE", True):
        items += lost_code(base, body, ignores)
    groups = lost_items.by_path(items, lambda name: names_it(name, body))
    removed = [r for r in removed if r.line not in fenced[r.path]]
    limits = (_number("RCO_MIN_OVERLAP", 0.6), int(_number("RCO_MIN_WORDS", 5)))
    found = [] if removal_ok else missing(removed, added, *limits)
    outside = sent_outside(removed, added, gone, *limits) if links_on else []
    swapped = {(path, line, ident) for path, line, _, ident, _ in outside}
    dropped = [d for d in dropped_crossrefs(removed, added, gone, *limits)
               if (d[0], d[1], d[3]) not in swapped] if crossrefs_on else []
    severity = "error" if fail else "warning"
    for path, line, snippet in found:
        print(f"::{severity} file={diffscope.escape_property(path)},line={line}::Removed text appears nowhere "
              f"in this PR: '{shorten(snippet)}'. Fix: {ADVICE}")
    for path, line, snippet, ident in dropped:
        print(f"::{severity} file={diffscope.escape_property(path)},line={line}::The link to '{ident}' was dropped from a "
              f"sentence that stays: '{shorten(snippet)}'. Fix: {XREF_ADVICE}")
    for path, line, snippet, ident, url in outside:
        print(f"::{severity} file={diffscope.escape_property(path)},line={line}::The link to the definition "
              f"'{ident}' now goes outside the lab's sites, to {shorten(url)}, in: '{shorten(snippet)}'. "
              f"Fix: {OUTSIDE_ADVICE}")
    for path, line, formula in lost:
        print(f"::{severity} file={diffscope.escape_property(path)},line={line}::The formula "
              f"'{shorten(formula)}' was dropped from a code comment or label. "
              f"Fix: {FORMULA_ADVICE}")
    for (path, kind), group in groups.items():
        print(f"::{severity} file={diffscope.escape_property(path)},line={group[0].line}::Removed {kind} "
              f"that nothing in the repository replaces: {lost_items.listing(group)}. {LOST_ADVICE[kind]}, "
              "or name it in the PR body with the reason (or write 'removed-content-ok: reason' "
              "there, or in an HTML comment on an added line).")
    print(f"Examined {len(removed)} removed line(s); {len(found)} sentence(s) "
          f"not found among the added lines; {len(dropped)} cross-reference(s) and "
          f"{len(lost)} formula(s) dropped; {len(outside)} definition link(s) sent "
          f"outside the lab; {sum(map(len, groups.values()))} id(s), "
          "function(s) or code file(s) lost.")
    return 1 if (found or dropped or outside or lost or groups) and fail else 0


if __name__ == "__main__":
    sys.exit(main())
