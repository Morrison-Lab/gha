#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a clickbait heading: a question, or a phrase that starts with an
interrogative word; or a heading that is only a prepositional phrase. Also flag
a theorem-type div's title that breaks the PDF build, and a link in a div's title.
List, without failing, the titles that hold the word "and".

The lab's rule (Ezra, 2026-11-03, after lds headings such as "What the
coefficients mean", "Fitting: where the cost comes from" and "How sure are the
coefficients?"): a heading names its content, as a verb phrase that names what
the section does or a plain statement of the result. It is not a question, and
neither it nor a phrase after a colon begins with who, whom, whose, what,
when, where, why, how or which. Nor is it only a prepositional phrase, such
as "From a data table to the design matrix" or "In code", which names a
direction or a place rather than the content (Ezra, 2026-12-09). Rule text:
psw, ``chapters/paper-organization.qmd``, "Subsection headings".

Flagged, in a heading the diff adds:

- **A question.** The heading text ends with ``?``.
- **An interrogative start.** The heading, or any phrase after a colon in it,
  begins with one of the words above.
- **A bare prepositional phrase.** The heading, or a phrase after a colon,
  begins with a preposition and a space, and holds no clause: no comma outside
  math or code, and none of a short list of finite verbs. So a result title
  that opens with a condition ("Without an intercept, the residuals need not
  add up to zero") passes, as does a hyphenated compound ("In-sample error").
  "Past" is not in the list, since in a title it is usually an adjective, and
  "at most" and "at least" are read as quantifiers. The title of a result div
  (``#thm-``, ``#lem-``, ``#prp-``, ``#cor-``, ``#cnj-``) is skipped by this
  rule, since it is a sentence and ``check-result-titles`` judges it. The
  clause test is a heuristic: a comma-free heading sentence with an unlisted
  verb, or a set phrase such as "With replacement", takes the allow comment.

- **A closing bracket in a theorem-type div's title.** The title of a
  ``#def-``, ``#thm-``, ``#exm-`` or other theorem-type div becomes the
  optional argument of a LaTeX environment, which ends at the first ``]``
  outside braces, even in math. So "The uniform distribution on $[0, \beta]$"
  breaks the PDF build, which runs only after the merge (gha#1997). A
  ``name="..."`` attribute is a title too.
- **A link in a div's title.** The title of a theorem-type div, a proof, a
  remark, a solution, or a callout (``.videos``, ``.reading``, ``.objectives``,
  ``.recall``, and ``.notation`` included) holds no inline Markdown link, URL in
  angle brackets, or crossref (Ezra, 2026-12-23: "let's stop hyperlinking in div
  titles"). The link goes on the same words in the body. Such a link to an
  anchor on the page also breaks the PDF, since Pandoc writes ``[x](#def-y)``
  as ``\hyperref[def-y]{x}``. A section heading, a tab's label, and a
  citation are not counted. Neither are a reference-style link, raw HTML, or a
  title inside a further div nested in the titled one.
- **An example's title that says "example".** The title of an ``#exm-`` div that
  opens with "Example" or "Numerical example", or of an ``#exr-`` div that opens
  with "Exercise:", repeats the label the div already renders ("Example 2.1")
  (Ezra on sds#820, "seems like over explaining/metacommentary",
  ai-config#7774). The title names what the div shows.
- **A remark title that joins two topics.** The title of a ``#rem-`` div or a
  ``.remark`` div holds ", and" with no earlier comma, such as "Notation, and
  the inclusive 'or'": such a remark makes two points, and each should be its
  own div with its own id (psw#1052, gha#3012). A comma before it makes the
  "and" end a list instead ("A, B, and C"), which passes. On 158 titles with
  "and" in mcs, dsc, ifp, and csci201, this rule flagged 7 remark titles, 5 of
  which were worth splitting; on examples and definitions the same rule was
  right 5 times in 14, so it does not judge them. A remark whose two halves
  are one point takes ``<!-- check-and-in-titles: allow: <reason> -->``.

Listed for review, and never a failure: any other heading or div title that holds the
word "and", which often means two topics (psw, "Give each heading one topic").
The list goes to the log and the job summary (``and_titles.py``, psw#803).

Also flagged, by the same rules: the title of a fenced div or callout,
which is a heading written inside the div (the ``####`` line that opens a
definition, example or exercise) or a ``title="..."`` attribute on the div's
opening fence (Ezra, 2026-11-03: "titles like this").

What is not counted: headings inside code fences, HTML comments or YAML front
matter; a line carrying ``<!-- check-heading-titles: allow -->``.

Design notes, in the model of ``check-heading-levels`` (whose heading scanner
this reuses):

- **Diff-scoped by default.** A finding is reported only when the heading line
  was added, so existing headings are not swept (Ezra, 2026-11-03). A line
  whose only change is to its links is not an added line for the other rules,
  but it is for the link rule when it gained a link.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``HTT_WHOLE_TREE=true`` scans the
  whole tree, which measures how many headings the corpus carries.
- **Failing by default** (agents ignore warnings; Ezra, 2026-11-02).

Configuration (environment variables, set by the composite action):
  HTT_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  HTT_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  HTT_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  HTT_FAIL          "false" => warn only; default "true".
  HTT_WHOLE_TREE    "true" => scan every tracked matching file in full.
"""

import importlib.util
import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import and_titles  # noqa: E402
import diffscope  # noqa: E402
from title_words import INTERROGATIVES, PREPOSITIONS  # noqa: E402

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


hl = _load_sibling("check-heading-levels")
ods = hl.ods

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
ALLOW_MARKER = "check-heading-titles: allow"
# Mutes the review list alone. The name is that of the psw script it came from.
AND_ALLOW_RE = re.compile(r"<!--\s*check-and-in-titles:\s*allow:\s*\S")

START_RE = re.compile(r"^[\"'(\[*_\s]*(" + "|".join(INTERROGATIVES) + r")\b",
                      re.IGNORECASE)
# A space must follow, so a hyphenated compound ("In-sample error",
# "Out-of-bag error") and a longer word ("Overfitting") pass. "At most" and
# "at least" are quantifiers ("At most one root"), not prepositions.
PREP_RE = re.compile(r"^[\"'(\[*_\s]*(?!at\s+(?:most|least)\b)(" +
                     "|".join(PREPOSITIONS) + r")\s+", re.IGNORECASE)
# A title that opens with a prepositional phrase and then goes on to a clause
# is a sentence, as a result title must be ("Without an intercept, the
# residuals need not add up to zero"). A comma, or a common finite verb,
# marks the clause, so such a title passes.
CLAUSE_RE = re.compile(r",|\b(is|are|was|were|has|have|had|does|do|can|"
                       r"cannot|need|needs|equals|equal|gives|give|holds|"
                       r"hold|differs|differ|becomes|become|stays|remain|"
                       r"remains)\b", re.IGNORECASE)
# A math span or code span may hold a comma that is not a clause break.
SPAN_RE = re.compile(r"\$[^$]*\$|`[^`]*`")
ADVICE = ("name what the section does with a verb phrase, or state the "
          "result (psw, Subsection headings), or add "
          "<!-- check-heading-titles: allow -->")


class Finding(NamedTuple):
    path: str
    line: int
    kind: str
    message: str


def phrases(text: str) -> List[str]:
    """The heading and each phrase after a colon, without attributes."""
    plain = hl.ATTR_RE.sub("", text).strip()
    return [plain] + [p for p in plain.split(":")[1:]]


def heading_findings(text: str) -> List[Tuple[str, str]]:
    """The (kind, message) pairs for one heading's text."""
    plain = hl.ATTR_RE.sub("", text).strip()
    out: List[Tuple[str, str]] = []
    if plain.rstrip("*_\"')] ").endswith("?"):
        out.append(("question", f"Heading '{plain}' is a question. "
                                f"Fix: {ADVICE}"))
    for phrase in phrases(text):
        m = START_RE.match(phrase)
        if m:
            out.append(("interrogative",
                        f"Heading '{plain}' has a phrase starting with "
                        f"'{m.group(1)}'. Fix: {ADVICE}"))
            break
    for phrase in phrases(text):
        m = PREP_RE.match(phrase)
        if m and not CLAUSE_RE.search(SPAN_RE.sub("x", phrase)):
            out.append(("prepositional",
                        f"Heading '{plain}' has a phrase starting with the "
                        f"preposition '{m.group(1)}'. Fix: {ADVICE}"))
            break
    return out


# A result div's title is a sentence, which check-result-titles judges. One
# with no comma and an unlisted verb ("Under mild conditions the estimator
# converges") would read here as a bare prepositional phrase, so the
# prepositional rule skips it.
RESULT_DIV_RE = re.compile(r"#(thm|lem|prp|cor|cnj)-")
TITLE_ATTR_RE = re.compile(r"""(?<![\w-])title\s*=\s*(?:"([^"]*)"|'([^']*)')""")
NAME_ATTR_RE = re.compile(r"""(?<![\w-])name\s*=\s*(?:"([^"]*)"|'([^']*)')""")
# The divs that Quarto writes as \\begin{definition}[title] in a PDF.
THEOREM_DIV_RE = re.compile(r"#(?:thm|lem|cor|prp|cnj|def|exm|exr|rem|sol|alg)-"
                            r"|(?<![\w-])\.(?:proof|remark|solution)(?![\w-])"
                            r"|^\s*(?:proof|remark|solution)\s*$")
# Pandoc's rule for dollar math: no space just inside either dollar sign, and
# no digit after the closing one, so "$5 or $6" is not math.
MATH_SPAN_RE = re.compile(r"(?<!\\)\$(?!\s)([^$]+)(?<![\s\\])\$(?!\d)|\\\((.+?)\\\)")
# The divs whose title takes no link: the ones above, data divs, and callouts,
# with the types that the notes sites' custom-callout settings add. A callout's
# class may stand alone without braces, as in "::: callout-note".
_CALLOUTS = r"(?:callout-[\w-]+|videos|reading|objectives|recall|notation)"
TITLED_DIV_RE = re.compile(THEOREM_DIV_RE.pattern + rf"|#dat-|(?<![\w-])\.{_CALLOUTS}(?![\w-])"
                           rf"|^\s*{_CALLOUTS}\s*$")
AUTOLINK_RE = re.compile(r"<https?://[^>\s]+>")
CROSSREF_RE = re.compile(r"(?<![\w\\/])@(?:\w+:)?(?:thm|lem|cor|prp|cnj|def|exm|exr|rem|sol"
                         r"|alg|dat|fig|tbl|lst|eq|sec|nte|tip|wrn|imp|cau)-[\w-]*\w", re.IGNORECASE)


def has_open_bracket(title: str) -> bool:
    """Whether ``title`` puts a ``]`` that no brace group encloses in LaTeX."""
    title = re.sub(r"`[^`]*`", "", title)
    for span in MATH_SPAN_RE.finditer(title):
        depth = 0
        for ch in re.sub(r"\\[{}]", "", span.group(1) or span.group(2)):
            depth += (ch == "{") - (ch == "}")
            if ch == "]" and depth <= 0:
                return True
    return False


def bracket_finding(path: str, line: int, title: str) -> Finding:
    """The finding for a title whose ``]`` ends it early in LaTeX."""
    return Finding(
        path, line, "bracket",
        f"The title '{title}' puts a ']' outside braces in the LaTeX, which ends the "
        "title early in the PDF and breaks its build. Fix: put a math bracket in "
        "braces, as in $[0, 1{]}$, use a macro that does, or reword the title (gha#1997)")


def link_count(text: str) -> int:
    """How many links ``text`` renders: inline links, ``<https://...>``, and crossrefs."""
    text = MATH_SPAN_RE.sub("x", re.sub(r"`[^`]*`", "x", text))
    bare = diffscope.strip_links(text)
    # Each stripped inline link drops one "](" that is not an image's.
    inline = text.count("](") - bare.count("](")
    return inline + len(AUTOLINK_RE.findall(bare)) + len(CROSSREF_RE.findall(bare))


REMARK_DIV_RE = re.compile(r"#rem-|(?<![\w-])\.remark(?![\w-])|^\s*remark\s*$")


def joins_two_topics(title: str) -> bool:
    """Whether ``title`` holds ", and" with no earlier comma, outside math and code."""
    verdict = and_titles.classify(prose_of(hl.ATTR_RE.sub("", title).strip()))
    return verdict is not None and verdict[1] == and_titles.COMMA_BEFORE_AND


# "Example", "A worked example:", "Numerical examples of ...". An exercise may ask
# for examples ("Examples of binary variables"), so there a colon or the end of
# the title must follow.
_KINDS = r"(?:(?:numerical|numeric|worked|simple|toy|small|simulated|real-data) )?"
TYPE_PREFIX_RES = (
    (re.compile(r"#exm-"),
     re.compile(rf"^(?:an? )?{_KINDS}examples?(?: \d+)?\s*(?::|$|(?:of|for)\b)", re.IGNORECASE)),
    (re.compile(r"#exr-"),
     re.compile(rf"^(?:an? )?{_KINDS}(?:examples?|exercises?)(?: \d+)?\s*(?::|$)", re.IGNORECASE)),
)


def repeats_type(attrs: str, title: str) -> bool:
    """Whether an example's or exercise's ``title`` opens with the div's own label."""
    plain = hl.ATTR_RE.sub("", title).strip(" *_")
    return any(div.search(attrs) and prefix.match(plain) for div, prefix in TYPE_PREFIX_RES)


def type_prefix_finding(path: str, line: int, title: str) -> Finding:
    """The finding for a title that opens with the div's own label."""
    return Finding(
        path, line, "type-prefix",
        f"The title '{title}' repeats the label that the div already renders. Fix: drop "
        "the prefix and name what the div shows (ai-config#7774), or add "
        "<!-- check-heading-titles: allow -->")


def joined_remark_finding(path: str, line: int, title: str) -> Finding:
    """The finding for a remark title that joins two topics with ", and"."""
    return Finding(
        path, line, "joined-remark",
        f"The remark title '{title}' joins two topics with ', and', so the remark makes "
        "two points. Fix: split it into two remarks, each with its own title and id, "
        "keeping the old id on the half that existing links mean (psw#1052); or, if "
        "the two halves are one point, add <!-- check-and-in-titles: allow: <reason> -->")


def link_finding(path: str, line: int, title: str) -> Finding:
    """The finding for a div title that holds a link."""
    return Finding(
        path, line, "link",
        f"The div title '{title}' holds a link. Fix: leave the title's words plain and "
        "link them where the div's body uses them (psw, Subsection headings), or add "
        "<!-- check-heading-titles: allow -->")


def linked_lines(diff: str) -> Dict[str, Set[int]]:
    """Added lines that hold more links than any deleted copy of their text.

    ``diffscope.new_lines`` passes a line whose only change is to its links, so
    it alone would miss a link added to a title that was already there.
    """
    added, deleted = diffscope.parse_diff(diff)
    before: Dict[str, int] = {}
    for text in deleted:
        bare = diffscope.strip_links(text).lstrip()
        before[bare] = max(link_count(text), before.get(bare, 0))
    return {path: {n for n, text in lines.items()
                   if link_count(text) > before.get(diffscope.strip_links(text).lstrip(), 0)}
            for path, lines in added.items()}


def div_names(path: str) -> List[Tuple[int, str]]:
    """(line, text) of each theorem-type div's ``name`` attribute."""
    return [(line, m.group(1) or m.group(2) or "")
            for line, attrs in div_openings(path) if THEOREM_DIV_RE.search(attrs)
            for m in [NAME_ATTR_RE.search(attrs)] if m]


def div_titles(path: str) -> List[Tuple[int, str]]:
    """(line, text) of each title written inside a fenced div in ``path``.

    A title is a heading line inside a div, or the ``title`` attribute on a
    div's opening fence. Code fences, comments and front matter are skipped.
    """
    return [(line, text) for line, text, _ in div_titles_in_results(path)]


def div_titles_in_results(path: str) -> List[Tuple[int, str, bool]]:
    """``div_titles``, each with a flag: is its innermost div a result?"""
    return [(line, text, bool(RESULT_DIV_RE.search(attrs)))
            for line, text, attrs in div_titles_with_attrs(path)]


def div_titles_with_attrs(path: str) -> List[Tuple[int, str, str]]:
    """``div_titles``, each with the attributes of its innermost div."""
    return [(line, text, attrs) for line, kind, text, attrs in walk_divs(path)
            if kind == "title"]


def div_openings(path: str) -> List[Tuple[int, str]]:
    """(line, attributes) of each fenced div ``path`` opens."""
    return [(line, attrs) for line, kind, _, attrs in walk_divs(path)
            if kind == "open"]


def walk_divs(path: str) -> List[Tuple[int, str, str, str]]:
    """(line, "open" or "title", text, div attributes) for each div and title."""
    lines = hl.read_lines(path)
    if lines is None:
        return []
    out: List[Tuple[int, str, str, str]] = []
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    in_yaml = bool(lines) and lines[0].strip() == "---"
    stack: List[str] = []
    for idx, original in enumerate(lines):
        if in_yaml:
            if idx > 0 and original.strip() in ("---", "..."):
                in_yaml = False
            continue
        raw = original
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
        if dm:
            if dm.group(2):
                stack.append(dm.group(2))
                out.append((idx + 1, "open", "", stack[-1]))
                tm = TITLE_ATTR_RE.search(dm.group(2))
                if tm:
                    out.append((idx + 1, "title", tm.group(1) or tm.group(2),
                                stack[-1]))
            elif stack:
                stack.pop()
            continue
        hm = hl.HEADING_RE.match(raw)
        if hm and stack:
            out.append((idx + 1, "title", hm.group(2), stack[-1]))
    return out


def scan_file(path: str, root: str) -> List[Finding]:
    """Findings for the headings and div titles written in ``path`` itself."""
    lines = hl.read_lines(path) or []
    found: List[Finding] = []
    titles = div_titles_with_attrs(path)
    result_lines = {line for line, _, attrs in titles if RESULT_DIV_RE.search(attrs)}

    def keep(line: int, kind: str) -> bool:
        return not (kind == "prepositional" and line in result_lines)

    for heading, own in hl.scan_headings(path, root):
        if not own:
            continue
        if ALLOW_MARKER in lines[heading.line - 1]:
            continue
        for kind, message in heading_findings(heading.text):
            if keep(heading.line, kind):
                found.append(Finding(heading.path, heading.line, kind,
                                     message))
    for line, text, attrs in titles:
        if ALLOW_MARKER in lines[line - 1]:
            continue
        if THEOREM_DIV_RE.search(attrs) and has_open_bracket(text):
            found.append(bracket_finding(path, line, text))
        if TITLED_DIV_RE.search(attrs) and link_count(text):
            found.append(link_finding(path, line, text))
        if (REMARK_DIV_RE.search(attrs) and not AND_ALLOW_RE.search(lines[line - 1])
                and joins_two_topics(text)):
            found.append(joined_remark_finding(path, line, text))
        if repeats_type(attrs, text):
            found.append(type_prefix_finding(path, line, text))
        for kind, message in heading_findings(text):
            if keep(line, kind):
                found.append(Finding(path, line, kind, message))
    for line, text in div_names(path):
        if ALLOW_MARKER in lines[line - 1]:
            continue
        if has_open_bracket(text):
            found.append(bracket_finding(path, line, text))
        if link_count(text):
            found.append(link_finding(path, line, text))
    return found


def titles_with_and(path: str, root: str) -> List[and_titles.AndTitle]:
    """The headings and div titles in ``path`` that hold "and", for review."""
    lines = hl.read_lines(path) or []
    own = [(h.line, h.text) for h, is_own in hl.scan_headings(path, root) if is_own]
    out: List[and_titles.AndTitle] = []
    for line, text in own + div_titles(path) + div_names(path):
        if ALLOW_MARKER in lines[line - 1] or AND_ALLOW_RE.search(lines[line - 1]):
            continue
        title = hl.ATTR_RE.sub("", text).strip()
        verdict = and_titles.classify(prose_of(title))
        if verdict:
            out.append(and_titles.AndTitle(path, line, title, *verdict))
    return out


def prose_of(title: str) -> str:
    """``title`` with an ``x`` for each code or math span, and no link targets."""
    return diffscope.strip_links(MATH_SPAN_RE.sub("x", re.sub(r"`[^`]*`", "x", title)))


class Report(NamedTuple):
    findings: List[Finding]
    files: int
    skipped: bool
    with_and: Sequence[and_titles.AndTitle] = ()


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
    """Report findings whose heading line was added since ``base_ref``."""
    root = os.getcwd()
    listing = ods._git_paths(["ls-files", "--", *globs])
    if listing is None:
        return Report([], 0, True)
    files = [f for f in listing
             if f and not ods._ignored(f, ignores)]
    keep: Dict[str, Set[int]] = {}
    linked: Dict[str, Set[int]] = {}
    if not whole_tree:
        if not base_ref:
            return Report([], 0, True)
        base = ods._run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, True)
        diff = ods._run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                             base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, True)
        keep = diffscope.new_lines(diff)
        linked = linked_lines(diff)
    kept: List[Finding] = []
    seen: Set[Tuple[str, int, str]] = set()
    with_and: List[and_titles.AndTitle] = []
    for rel in sorted(files):
        with_and.extend(t for t in titles_with_and(rel, root)
                        if whole_tree or t.line in keep.get(rel, set()))
        for f in scan_file(rel, root):
            key = (rel, f.line, f.kind)
            if key in seen:
                continue
            scope = linked if f.kind == "link" else keep
            if not whole_tree and f.line not in scope.get(rel, set()):
                continue
            seen.add(key)
            kept.append(Finding(rel, f.line, f.kind, f.message))
    return Report(kept, len(files), False, with_and)


def list_titles_with_and(titles: Sequence[and_titles.AndTitle]) -> None:
    """Write the review list to the log and, in a workflow, the job summary."""
    for line in and_titles.report_lines(titles):
        print(line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(and_titles.summary_section(titles))


def main() -> int:
    base_ref = os.environ.get("HTT_BASE_REF", "").strip()
    globs = os.environ.get("HTT_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = ods.compile_ignores(ods._split_list(os.environ.get("HTT_PATHS_IGNORE", "")))
    fail = ods._env_flag("HTT_FAIL", _DEFAULT_FAIL)
    whole_tree = ods._env_flag("HTT_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the heading-title check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every heading the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.files} file(s) (scope: {scope}).")
    list_titles_with_and(report.with_and)
    severity = "error" if fail else "warning"
    for f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(f.path)},line={f.line}::{f.message}")
    if not report.findings:
        print("No heading is a question, starts with an interrogative, "
              "is a bare prepositional phrase, or breaks the PDF title, "
              "and no div title holds a link.")
        return 0
    print(f"\n{len(report.findings)} heading(s) to fix.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
