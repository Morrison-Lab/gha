#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a result div whose title is not a declarative sentence.

The lab's rule (Ezra, 2026-11-20): the title of a result div (a theorem,
lemma, proposition, corollary, or conjecture) is a declarative sentence that
states the result.
A result with a customary name may put the name first, followed by a colon,
as in "Bias-variance decomposition: the expected test error is the variance
plus the squared bias plus the noise".
A noun phrase such as "Derivative of the logistic function" names the topic
of a result without saying what it is.
Rule text: psw, ``chapters/mathematical-writing.qmd``,
"Title a result with the sentence it states".

A title counts as a sentence when it holds a finite verb outside any
relative or subordinate clause, or when its math holds a relation
(``=``, ``<``, ``\le``, ``\in`` and the like).
The verb test is a word list, not a parser:
a finite verb is an auxiliary or copula (``is``, ``has``, ``can``, ...)
or a form of a verb from ``VERB_STEMS``.
Words that are nouns more often than verbs in a title
(``estimate``, ``bounds``, ``squares``, ``weights``, ...) are left out,
because a noun phrase such as "Bounds on the leverage" would otherwise pass.
Some of them, listed in ``OBJECT_VERBS``, count when an article or another
word that opens an object follows ("The ones vector sums the entries").
The first word of a title never counts as its verb,
and the words after ``that``, ``which``, ``when``, ``if`` and the like are
dropped first, so "Number of models that best subset selection fits"
is still flagged.
So a sentence whose only verb is missing from the list is flagged:
add the verb to ``VERB_STEMS``, or mark the line with
``<!-- check-result-titles: allow: <reason> -->``.

A second rule (Ezra, 2026-11-20) asks the statement, the text of the div
after its title, to say the title's sentence again twice: once in words and
once in full mathematical notation.
Psw text: "State the title's sentence again in the statement, in words and in
symbols".
The check flags a result div whose statement has no display formula
(``$$ ... $$`` or a raw ``equation``/``align``-style environment), and one
whose statement has no line of prose: a line with at least ``MIN_PROSE_WORDS``
words once math, links' targets and code are removed.
The prose must also state the conclusion (Ezra, 2026-12-02, on
Morrison-Lab/pds#565, where "For a random variable $X$ ... and a constant
$c$:" led into the only statement of the result, a display).
A sentence counts when it has a verb outside math after its first word,
unless it only names hypotheses: it opens with "let", "suppose" and the like
with no "then", or it opens with "for", "if", "when", "whenever", "given",
"assume" or "assuming" and its main clause after the first comma has no verb.
A conclusion written only in math ("Then $f(x) = 0$.") does not count.
Whether the prose says what the title says needs the meaning of both, so it
is left to review.
A statement that is rightly all prose (a result about an algorithm, say) takes
``<!-- check-result-titles: allow-statement: <reason> -->`` anywhere in the
div.
A statement finding is reported when a pull request adds any line of the div,
from its opening fence to its closing one.

A third rule (Ezra, 2026-11-23) asks the statement to name each hypothesis in
words, with its symbol beside it: "a nonnegative random variable $X$", not
"a random variable $X$ with $X \ge 0$".
Psw text: the end of "State the title's sentence again in the statement, in
words and in symbols".
Whether a condition is named in words needs the meaning of the sentence, so
the check flags the one form it can see: inline math holding an inequality
(``<``, ``\ge``, ``\ne``, ...) right after a cue word (``with``, ``where``,
``if``, ``let``, ``such that``, ``for every``, ...).
It drops an inequality in a subscript or superscript (an index range), math
that defines a symbol (``\eqdef``, a set-builder ``\{ ... \}``), and math
after "there is" in the same sentence, which the result asserts rather than
assumes.
Measured 2026-11-23 over pds, lds, mds, sds and psw (whole tree): 131
statements flagged.
Each flagged math span in that report, read by hand, restricts a quantity in
symbols alone, such as ``$a > 0$``, ``$\E{X^2} < \infty$`` or
``$\vcoef \neq \vzero$``; four spans that defined a symbol or stated a
conclusion were the reason for the three exclusions above.
A statement where the symbols are clearer takes
``<!-- check-result-titles: allow-hypothesis: <reason> -->`` anywhere in the
div.
It shares the statement rule's scope: any added line of the div.

The title is the ``title="..."`` attribute on the div's opening fence,
or else the first heading written directly inside the div.
Code fences, HTML comments and YAML front matter are not read.

Design notes, in the model of ``check-heading-titles``:

- **Diff-scoped by default.** A finding is reported only when the title line
  was added, so existing titles are not swept.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips with a warning. ``CRT_WHOLE_TREE=true`` scans the
  whole tree, which measures how many titles a corpus carries.
- **Failing by default** (agents ignore warnings; Ezra, 2026-11-02).
  Measured 2026-11-20 over Morrison-Lab/lds (144 result divs, whole tree):
  the check flagged 76 titles, and each one read by hand was a noun phrase,
  a gerund phrase, or a bare name.

Configuration (environment variables, set by the composite action):
  CRT_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  CRT_GLOBS         Space-separated git pathspecs (default: '*.qmd').
  CRT_PATHS_IGNORE  Comma/newline-separated glob patterns to skip.
  CRT_PREFIXES      Space-separated div id prefixes of result divs
                    (default: 'thm lem prp cor conj').
  CRT_FAIL          "false" => warn only; default "true".
  CRT_WHOLE_TREE    "true" => scan every tracked matching file in full.
"""

import importlib.util
import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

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
DEFAULT_PREFIXES = "thm lem prp cor conj"
_DEFAULT_FAIL = True
ALLOW_RE = re.compile(r"check-result-titles:\s*allow\s*(?::|-->)")
STATEMENT_ALLOW_MARKER = "check-result-titles: allow-statement"
MIN_PROSE_WORDS = 4
DISPLAY_BLOCK_RE = re.compile(
    r"\$\$.*?\$\$|\\begin\{(\w+\*?)\}.*?\\end\{\1\}", re.S)
LINE_MARKER_RE = re.compile(r"^\s*(?:>\s*)*(?:[-*+]|\d+[.)])?\s*")
DISPLAY_ENV_RE = re.compile(
    r"\\begin\{(?:equation|align|alignat|gather|multline|flalign|eqnarray)\*?\}")

AUXILIARIES = frozenset("""
is are was were be been has have had does do did
can cannot could must may might will would shall should
""".split())

# Base forms of verbs that state results. Each also matches its third-person
# singular form, built by ``_third_person``.
VERB_STEMS = """
absorb achieve add agree apply approach approximate attain become belong
beat cancel carry cause choose classify coincide combine come commute compute contain
converge correspond create decompose decrease define depend determine differ divide
diverge dominate encourage equal exceed exist explain extend fail favor
flip follow generalize generate give grow hold hurt imply improve include
increase inherit integrate interpolate invert keep lie lose make minimize maximize
move multiply negate outperform overfit penalize permute predict preserve produce prove
raise recover reduce regularize remain reproduce require rescale rotate
satisfy select send separate shrink simplify solve stay stop succeed take tend transform
underfit vanish
""".split()

# Third-person forms of words that are usually nouns in a title, but verbs
# often enough in a result to keep. Their base forms stay out.
EXTRA_VERBS = frozenset("""
matches yields doubles shifts drops needs helps breaks passes crosses
fits lowers smooths turns
""".split())

# Words that are nouns in most titles ("Level sets of a linear function",
# "OLS estimates in vector notation") but verbs when an object that opens
# with one of ``OBJECT_OPENERS`` follows them ("Holm's procedure controls
# the family-wise error rate").
OBJECT_VERBS = frozenset("""
averages changes controls counts estimates factors form forms maps means
partition partitions sets share shares splits squares sum sums uses
""".split())
OBJECT_OPENERS = frozenset("""
a an the its their each every no only both all zero nothing
""".split())
# What a total is said to sum to: "sum to zero", "sums to $1$", "sum to 1".
SUM_FORMS = frozenset("sum sums".split())
SUM_TOTALS = frozenset("zero one x".split())


def _third_person(stem: str) -> str:
    if stem.endswith("y") and stem[-2:-1] not in ("a", "e", "i", "o", "u"):
        return stem[:-1] + "ies"
    if re.search(r"(s|x|z|ch|sh|o)$", stem):
        return stem + "es"
    return stem + "s"


VERBS = frozenset(VERB_STEMS) | frozenset(_third_person(s) for s in VERB_STEMS) | EXTRA_VERBS

# Words that open a relative or subordinate clause. A verb after one belongs
# to that clause, not to the title's main clause.
CLAUSE_OPENERS = frozenset("""
that which who whom whose where when whenever if unless because since
while although
""".split())

MATH_RELATION_RE = re.compile(
    r"(?<!\\)[=<>]|\\(?:le|ge|leq|geq|lt|gt|neq|ne|in|notin|ni|subset|subseteq|"
    r"supset|supseteq|approx|sim|simeq|cong|equiv|propto|eqdef|perp|ind|"
    r"implies|iff|Rightarrow|Leftrightarrow|Longrightarrow|to|mapsto)(?![A-Za-z])"
)
MATH_RE = re.compile(r"(?<!\\)\$([^$]+)(?<!\\)\$")
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
CODE_RE = re.compile(r"`[^`]*`")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z']*")
TITLE_ATTR_RE = re.compile(r"""(?<![\w-])title\s*=\s*(?:"([^"]*)"|'([^']*)')""")

ADVICE = ("state the result as a declarative sentence, after its customary "
          "name and a colon if it has one (psw, Title a result with the "
          "sentence it states), or add "
          "<!-- check-result-titles: allow: <reason> -->")


# A hypothesis introduced by one of these words and written only as an
# inline inequality, such as "with $X \ge 0$" or "for every $a > 0$".
HYPOTHESIS_ALLOW_MARKER = "check-result-titles: allow-hypothesis"
HYPOTHESIS_CUE_RE = re.compile(
    r"\b(?:with|where|whenever|if|let|such\s+that|satisfying|assume|assuming|"
    r"suppose|for\s+(?:every|all|each|any|some))\s+(?<!\\)\$([^$]+)(?<!\\)\$",
    re.I)
INEQUALITY_RE = re.compile(
    r"(?<!\\)[<>]|\\(?:le|ge|leq|geq|leqslant|geqslant|lt|gt|neq|ne)(?![A-Za-z])")
# Math that defines a symbol rather than restricting one: "where $V = \{ i :
# ... < 1 \}$", "with $N \eqdef ...$".
DEFINING_MATH_RE = re.compile(r"\\eqdef|\\coloneqq|:=|\\\{|\\set\{|\\setb")
SCRIPT_GROUP_RE = re.compile(r"[_^]\{[^{}]*\}")
SENTENCE_START_RE = re.compile(r"[.!?:;]\s+|\n\s*\n")
EXISTENTIAL_RE = re.compile(r"\bthere\s+(?:is|are|exists?)\b", re.I)


def _states_inequality(math: str) -> bool:
    """Whether ``math`` restricts a quantity with an inequality.

    An inequality inside a subscript or superscript (``\\sum_{k \\ne j}``)
    is an index range, not a hypothesis, so script groups are dropped first.
    """
    if DEFINING_MATH_RE.search(math):
        return False
    previous = None
    while previous != math:
        previous, math = math, SCRIPT_GROUP_RE.sub("", math)
    return bool(INEQUALITY_RE.search(math))

HYPOTHESIS_ADVICE = ("name the condition in words with its symbol beside it, "
                     "as in 'a nonnegative random variable $X$' or 'a positive "
                     "number $a$' (psw, State the title's sentence again in "
                     "the statement, in words and in symbols), or add "
                     "<!-- check-result-titles: allow-hypothesis: <reason> --> "
                     "in the div")


STATEMENT_ADVICE = ("say the title's sentence again in the statement, once in "
                    "words and once as a displayed formula (psw, State the "
                    "title's sentence again in the statement, in words and in "
                    "symbols), or add <!-- check-result-titles: "
                    "allow-statement: <reason> --> in the div")


class Finding(NamedTuple):
    path: str
    line: int
    kind: str
    message: str
    # Lines whose addition puts the finding in scope; the title line alone
    # for a title finding, the whole div for a statement finding.
    span: Tuple[int, int] = (0, 0)


def _is_object_verb(words: List[str], i: int) -> bool:
    """Whether a word that is often a noun is the verb of its title.

    It is when the next word opens an object, or, for "sum", when "to" and a
    total follow. ``words`` holds no digits, so "sum to 1" ends at "to".
    """
    if words[i] not in OBJECT_VERBS:
        return False
    following = words[i + 1:i + 3]
    if following and following[0] in OBJECT_OPENERS:
        return True
    return (words[i] in SUM_FORMS and following[:1] == ["to"]
            and (len(following) == 1 or following[1] in SUM_TOTALS))


def is_sentence(title: str) -> bool:
    """Whether ``title`` reads as a declarative sentence."""
    text = hl.ATTR_RE.sub("", title).strip()
    text = LINK_RE.sub(r"\1", text)
    text = CODE_RE.sub(" X ", text)
    for math in MATH_RE.findall(text):
        if MATH_RELATION_RE.search(math):
            return True
    text = MATH_RE.sub(" X ", text)
    words = [w.lower() for w in WORD_RE.findall(text)]
    for i, word in enumerate(words):
        if i > 0 and word in CLAUSE_OPENERS:
            words = words[:i]
            break
    return any(w in AUXILIARIES or w in VERBS or w.endswith("n't")
               or _is_object_verb(words, i)
               for i, w in enumerate(words) if i > 0)


def _result_id(attrs: str, prefixes: List[str]) -> Optional[str]:
    """The result div id named in a fence's attributes, if any."""
    for m in re.finditer(r"#([A-Za-z][\w-]*)", attrs):
        ident = m.group(1)
        if ident.split("-", 1)[0] in prefixes and "-" in ident:
            return ident
    return None


class ResultDiv(NamedTuple):
    ident: str
    start: int  # line of the opening fence
    end: int  # line of the closing fence (the last line if unclosed)
    title_line: Optional[int]
    title: Optional[str]
    statement: List[Tuple[int, str]]  # (line, text) after the title


def result_divs(path: str, prefixes: List[str]) -> List[ResultDiv]:
    """Every result div in ``path``, with its title and statement lines."""
    lines = hl.read_lines(path)
    if lines is None:
        return []
    done: List[ResultDiv] = []
    # One entry per open div: a mutable record for a result div, else None.
    records: List[Optional[dict]] = []

    def innermost() -> Optional[dict]:
        for rec in reversed(records):
            if rec is not None:
                return rec
        return None

    def close(rec: dict, end: int) -> None:
        done.append(ResultDiv(rec["ident"], rec["start"], end, rec["title_line"],
                              rec["title"], rec["statement"]))

    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    in_yaml = bool(lines) and lines[0].strip() == "---"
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
            if records and records[-1] is not None:
                records[-1]["searching"] = False
            continue
        dm = ods.DIV_RE.match(raw)
        if dm:
            if dm.group(2):
                if records and records[-1] is not None:
                    records[-1]["searching"] = False
                ident = _result_id(dm.group(2), prefixes)
                rec = None
                if ident:
                    rec = {"ident": ident, "start": idx + 1, "title_line": None,
                           "title": None, "statement": [], "searching": True}
                    tm = TITLE_ATTR_RE.search(dm.group(2))
                    if tm:
                        rec["title_line"] = idx + 1
                        rec["title"] = tm.group(1) or tm.group(2)
                        rec["searching"] = False
                records.append(rec)
            elif records:
                rec = records.pop()
                if rec is not None:
                    close(rec, idx + 1)
            continue
        rec = innermost()
        if rec is None or not raw.strip():
            continue
        if rec["searching"] and records[-1] is rec:
            rec["searching"] = False
            hm = hl.HEADING_RE.match(raw)
            if hm:
                rec["title_line"] = idx + 1
                rec["title"] = hm.group(2)
                continue
        rec["statement"].append((idx + 1, raw))
    for rec in reversed(records):
        if rec is not None:
            close(rec, len(lines))
    return sorted(done, key=lambda d: d.start)


def statement_gaps(statement: List[Tuple[int, str]]) -> List[str]:
    """Which of the two forms, ``prose`` and ``formula``, ``statement`` lacks.

    A display formula is a ``$$`` block or a raw display environment.
    A line of prose has at least ``MIN_PROSE_WORDS`` words once display
    blocks, inline math, link targets, code spans and list or quote markers
    are removed.
    """
    text = "\n".join(line for _, line in statement)
    has_formula = "$$" in text or bool(DISPLAY_ENV_RE.search(text))
    text = DISPLAY_BLOCK_RE.sub(" ", text)
    text = text.split("$$", 1)[0]  # an unclosed display runs to the end
    text = MATH_RE.sub(" ", text)
    text = LINK_RE.sub(r"\1", text)
    text = CODE_RE.sub(" ", text)
    has_prose = any(
        len(WORD_RE.findall(LINE_MARKER_RE.sub("", line))) >= MIN_PROSE_WORDS
        for line in text.split("\n"))
    gaps = [gap for gap, ok in (("prose", has_prose), ("formula", has_formula))
            if not ok]
    if has_prose and not states_conclusion_in_words(statement):
        gaps.append("conclusion")
    return gaps


# Sentences that open with one of these words name a hypothesis, not the
# result's conclusion, unless a "then" follows. "For", "if", "when",
# "whenever", "given", "assume" and "assuming" open a clause that ends at the
# first comma, and the main clause after it can still state the conclusion
# ("Given $X$, the variance is nonnegative").
HYPOTHESIS_OPENERS = frozenset("""
let suppose consider fix take
""".split())
COMMA_OPENERS = frozenset("""
for if when whenever given assume assuming
""".split())
THEN_RE = re.compile(r"\bthen\b", re.I)
# Base forms that a plural subject takes in a conclusion ("the deviations sum
# to zero"). They stay out of VERBS, where they would read noun titles such as
# "Sums of squares" as sentences.
PLURAL_VERBS = frozenset("sum".split())
PROSE_SENTENCE_RE = re.compile(r"[.!?:;](?=\s|$)|\n\s*\n")


def states_conclusion_in_words(statement: List[Tuple[int, str]]) -> bool:
    """Whether some sentence of ``statement`` states a conclusion in words.

    A conclusion is a sentence with a verb outside math after its first word.
    A sentence that only names hypotheses ("Let $X$ be a random variable",
    "For a random variable $X$ and a constant $c$:") does not count, and
    neither does a conclusion written only in math ("Then $f(x) = 0$.").
    """
    text = "\n".join(line for _, line in statement)
    # A display stands in for a noun inside its sentence, so a sentence that
    # resumes after it ("with the step size $$...$$ lowers the loss") keeps
    # its verb. A capital letter after the display starts a new sentence.
    text = DISPLAY_BLOCK_RE.sub(" X ", text)
    text = re.sub(r" X (\s*(?:\{#[^}]*\})?\s*)(?=[A-Z])", r" X .\1", text)
    text = re.sub(r"\{#[^}]*\}", " ", text)
    text = MATH_RE.sub(" X ", text)
    text = LINK_RE.sub(r"\1", text)
    text = CODE_RE.sub(" X ", text)
    text = "\n".join(LINE_MARKER_RE.sub("", line) for line in text.split("\n"))
    for sentence in PROSE_SENTENCE_RE.split(text):
        sentence = " ".join(sentence.split())
        thens = list(THEN_RE.finditer(sentence))
        if thens:
            sentence = sentence[thens[-1].end():]
        words = [w.lower() for w in WORD_RE.findall(sentence)]
        if not words:
            continue
        if not thens and words[0] in HYPOTHESIS_OPENERS:
            continue
        if not thens and words[0] in COMMA_OPENERS:
            if "," not in sentence:
                continue
            sentence = sentence.split(",", 1)[1]
            words = [w.lower() for w in WORD_RE.findall(sentence)]
        # A verb inside a relative clause counts too ("the probability that
        # all of them occur is ..."): cutting at "that" read such a sentence,
        # whose main verb follows the clause, as verbless.
        if any(w in AUXILIARIES or w in VERBS or w in PLURAL_VERBS
               or w.endswith("n't")
               for w in words[1:]):
            return True
    return False


def symbolic_hypotheses(statement: List[Tuple[int, str]]) -> List[str]:
    """Inline inequalities that state a hypothesis in symbols only.

    A hypothesis is the inline math right after a cue word (``with``,
    ``where``, ``if``, ``let``, ``such that``, ``for every``, ...) when that
    math holds an inequality (``<``, ``\\ge``, ``\\neq``, ...).
    Display blocks and code spans are not read.
    """
    text = "\n".join(line for _, line in statement)
    text = DISPLAY_BLOCK_RE.sub(" ", text)
    text = text.split("$$", 1)[0]
    text = CODE_RE.sub(" ", text)
    found = []
    for m in HYPOTHESIS_CUE_RE.finditer(text):
        if not _states_inequality(m.group(1)):
            continue
        # "there is an $s > 0$ with $f(s) < 1$": the math after the cue is
        # what the result asserts exists, not a hypothesis.
        sentence = SENTENCE_START_RE.split(text[:m.start()])[-1]
        if EXISTENTIAL_RE.search(sentence):
            continue
        found.append(m.group(1).strip())
    return found


def result_titles(path: str, prefixes: List[str]) -> List[Tuple[int, str, str]]:
    """(line, div id, title) of each result div's title in ``path``."""
    return [(d.title_line, d.ident, d.title) for d in result_divs(path, prefixes)
            if d.title_line is not None]


def scan_file(path: str, prefixes: List[str]) -> List[Finding]:
    """Findings for the result-div titles written in ``path``."""
    lines = hl.read_lines(path) or []
    found: List[Finding] = []
    for line, ident, title in result_titles(path, prefixes):
        if ALLOW_RE.search(lines[line - 1]):
            continue
        if is_sentence(title):
            continue
        plain = hl.ATTR_RE.sub("", title).strip()
        found.append(Finding(path, line, "not-a-sentence",
                             f"Title '{plain}' of #{ident} is not a "
                             f"declarative sentence. Fix: {ADVICE}", (line, line)))
    for div in result_divs(path, prefixes):
        div_lines = [lines[n - 1] for n in range(div.start, div.end + 1)]
        hypotheses = symbolic_hypotheses(div.statement)
        if hypotheses and not any(HYPOTHESIS_ALLOW_MARKER in t for t in div_lines):
            shown = ", ".join(f"${h}$" for h in hypotheses)
            found.append(Finding(path, div.title_line or div.start,
                                 "symbolic-hypothesis",
                                 f"The statement of #{div.ident} gives a "
                                 f"hypothesis only in symbols ({shown}). "
                                 f"Fix: {HYPOTHESIS_ADVICE}", (div.start, div.end)))
        if any(STATEMENT_ALLOW_MARKER in t for t in div_lines):
            continue
        gaps = statement_gaps(div.statement)
        if not gaps:
            continue
        missing = " and no ".join(
            {"prose": "sentence in words", "formula": "display formula",
             "conclusion": ("sentence that states its conclusion in words "
                            "(a lead-in that only names the hypotheses does "
                            "not count)")}[g]
            for g in gaps)
        found.append(Finding(path, div.title_line or div.start, "statement-forms",
                             f"The statement of #{div.ident} has no {missing}. "
                             f"Fix: {STATEMENT_ADVICE}", (div.start, div.end)))
    return sorted(found, key=lambda f: (f.line, f.kind))


class Report(NamedTuple):
    findings: List[Finding]
    files: int
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool, prefixes: Optional[List[str]] = None) -> Report:
    """Report findings whose title line was added since ``base_ref``."""
    prefixes = prefixes or DEFAULT_PREFIXES.split()
    listing = ods._git_paths(["ls-files", "--", *globs])
    if listing is None:
        return Report([], 0, True)
    files = [f for f in listing if f and not ods._ignored(f, ignores)]
    keep: Dict[str, Set[int]] = {}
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
        added, deleted = ods.parse_diff(diff)
        for rel, numbered in added.items():
            keep[rel] = {n for n, text in numbered.items()
                         if text.strip() and text not in deleted}
    kept: List[Finding] = []
    for rel in sorted(files):
        for f in scan_file(rel, prefixes):
            added_here = keep.get(rel, set())
            if not whole_tree and not any(
                    n in added_here for n in range(f.span[0], f.span[1] + 1)):
                continue
            kept.append(f)
    return Report(kept, len(files), False)


def main() -> int:
    base_ref = os.environ.get("CRT_BASE_REF", "").strip()
    globs = os.environ.get("CRT_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    prefixes = (os.environ.get("CRT_PREFIXES", DEFAULT_PREFIXES).split()
                or DEFAULT_PREFIXES.split())
    ignores = ods.compile_ignores(ods._split_list(os.environ.get("CRT_PATHS_IGNORE", "")))
    fail = ods._env_flag("CRT_FAIL", _DEFAULT_FAIL)
    whole_tree = ods._env_flag("CRT_WHOLE_TREE", False)

    report = run_check(base_ref, globs, ignores, whole_tree, prefixes)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(f"{level}Skipping the result-title check for this run "
              f"({reason}; not falling back to a whole-tree scan, which would "
              f"reflag every title the corpus already carries).")
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.files} file(s) (scope: {scope}).")
    severity = "error" if fail else "warning"
    for f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(f.path)},line={f.line}::{f.message}")
    if not report.findings:
        print("Every result-div title is a declarative sentence, and every "
              "statement says it in words and in a display formula, "
              "with its hypotheses named in words.")
        return 0
    titles = sum(f.kind == "not-a-sentence" for f in report.findings)
    statements = sum(f.kind == "statement-forms" for f in report.findings)
    hypotheses = sum(f.kind == "symbolic-hypothesis" for f in report.findings)
    print(f"\n{titles} result title(s) not a declarative sentence; "
          f"{statements} statement(s) missing prose or a display formula; "
          f"{hypotheses} statement(s) giving a hypothesis only in symbols.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
