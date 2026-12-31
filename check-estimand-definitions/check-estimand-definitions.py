#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flags a definition that sets a population quantity equal to an estimate,
or that defines an estimate without a link to what it estimates.

It reads every ``#def-`` div, for two of psw's rules in
``chapters/statistical-terms.qmd`` (Ezra, 2026-12-30, gha#3310):

- **Estimand and estimate mixed**: a defining equation has no estimate mark on its
  left side and one on its right side, as in
  ``\mathrm{BAcc} \eqdef \Est{\TPR}_{\mathrm{macro}}``. Define the population
  quantity first, and its estimate in a definition of its own.
- **Estimand not named**: the left side starts with an estimate mark, and the
  defining sentence links no definition of what is estimated.

An estimate mark is ``\est``, ``\Est``, ``\hat`` or ``\widehat``, or a macro of
``latex-macros/macros.qmd`` that prints one, such as ``\eATE``. A mark on an outcome,
as in ``\est{\Outvar}``, is a prediction and does not count. The first rule also
passes over a mark inside a probability, an expectation or a variance, since
``\Var{\est{\param}}`` is a population quantity, and over a term that its title or its
defining sentence describes as computed from data, such as a test statistic, a residual,
or a confidence interval.

What is not flagged: code fences, HTML comments, and a definition with
``<!-- estimand-ok: reason -->`` in it. The reason is required.

A definition is checked when the diff adds a line inside it, unless the diff only
moves it. No base-ref means that the run is skipped.
The check cannot tell whether a link names the right estimand, so it only warns
by default.

Configuration (environment variables, set by the composite action):
  ESTIMAND_DEFINITIONS_BASE_REF     Git ref/SHA to diff against; empty and not
                                    whole-tree => skip.
  ESTIMAND_DEFINITIONS_GLOBS        Space-separated git pathspecs (default: '*.qmd').
  ESTIMAND_DEFINITIONS_PATHS_IGNORE Comma/newline-separated glob patterns to skip.
  ESTIMAND_DEFINITIONS_FAIL         "true" => blocking; default "false".
  ESTIMAND_DEFINITIONS_WHOLE_TREE   "true" => check every definition in the tree.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Callable, Container, Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check-common"))
import diffscope  # noqa: E402

# The div reader and the git plumbing are check-definition-equations', and the
# definition links are check-result-definition-links', so the checks cannot drift apart.
_LINKS_PATH = (Path(__file__).resolve().parent.parent / "check-result-definition-links"
               / "check-result-definition-links.py")
_spec = importlib.util.spec_from_file_location("check_result_definition_links_base", _LINKS_PATH)
assert _spec is not None and _spec.loader is not None
links = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(links)
base = links.base

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = False
MACROS_FILE = "latex-macros/macros.qmd"
ALLOW_RE = re.compile(r"<!--\s*estimand-ok:\s*(?!-->)\S", re.IGNORECASE)

PRINTED_MARKS = ("est", "Est", "hat", "widehat")
MACRO_DEF_RE = re.compile(
    r"^\s*\\(?:def|(?:provide|new|renew)command\*?)\s*\{?\\([A-Za-z]+)\}?(?:\[\d\])?(.*)$")
COMMAND_RE = re.compile(r"\\([A-Za-z]+)")
# What a prediction or a guess puts under its hat: a variable, or the function that predicts one.
PREDICTED_RE = re.compile(
    r"\s*\{?\s*(?:\\v(?:ec|ecf)?\s*\{?\s*)?"
    r"(?:\\(?:Outvar|outvar|outvari|Outspace|voutvar|predfn|Noise|noise|fitted)(?![A-Za-z])|[xXyY](?![A-Za-z]))")
# These hold a population quantity whatever their argument is.
POPULATION_RE = re.compile(
    r"\\(?:E|Ef|Es|Pr|Prf|P|Var[ft]?|SD|SDf|SE|Cov|Covf|Corr|condE|condPr|condVar|"
    r"expect|MSE|maxMSE|Pf|mutinfof?|Bias)(?![A-Za-z])")
OPTIONAL_LEFT_RE = re.compile(
    r"(?:\s|&|\{|\\(?:b(?:a|egin\{\w+\*?\})|left|boxed|vec|vecf|v|red|blue|teal)(?![A-Za-z]))*")
# A term that one of these words describes is computed from a data set, as a test statistic
# or a residual is, so an estimate on its right side is no mix-up.
# "test", "predict", "sample" and "train" count only in phrases, since "the sensitivity of a
# test" and "a classifier's predictions" describe population quantities too.
DATA_WORD_RE = re.compile(
    r"\b(?:statistic|residual|interval|deviance|pooled|imputation|observed|observation|data\b|fitted|"
    r"test (?:set|error)|training (?:set|error)|predicted (?:value|probability|outcome|class)|"
    r"sample (?:mean|variance|covariance|correlation|proportion|quantile|size)|"
    r"bootstrap|cross-validated|cross-validation|standard error|likelihood estimate)",
    re.IGNORECASE)
# A title that names a test, as "Wald test" does and "Sensitivity of a test" does not.
TEST_TITLE_RE = re.compile(r"\s*#+(?:(?!\bof\b).)*\btest\b", re.IGNORECASE)
ROW_RE = re.compile(r"\\\\(?:\[[^\]]*\])?|\\q?quad(?![A-Za-z])")
LINK_ID_RE = re.compile(r"def-[A-Za-z0-9_-]+")
# A link to one of these says what kind of thing the term is, not what it estimates.
GENERIC_IDS = frozenset({
    "def-estimate", "def-estimator", "def-estimand", "def-estimation", "def-statistic",
    "def-sample-statistic", "def-model", "def-data-set", "def-dataset", "def-sample"})


class Equation(NamedTuple):
    left: str
    right: str


class Marks(NamedTuple):
    estimates: Set[str]  # the macros that print an estimate mark, less those for an outcome
    hats: Set[str]  # these and the macros that print one on an outcome


class Finding(NamedTuple):
    path: str
    line: int
    message: str


def macro_bodies(text: str) -> Dict[str, str]:
    """The body of each one-line macro definition in ``text``, by name."""
    found = (MACRO_DEF_RE.match(line) for line in text.splitlines())
    return {m.group(1): m.group(2) for m in found if m}


def closure(bodies: Dict[str, str], prints: Callable[[str, Set[str]], object]) -> Set[str]:
    """``PRINTED_MARKS`` and each macro that prints one of them, directly or not."""
    names = set(PRINTED_MARKS)
    grew = True
    while grew:
        new = {name for name, body in bodies.items() if name not in names and prints(body, names)}
        names |= new
        grew = bool(new)
    return names


def mark_names(text: str) -> Marks:
    """The macros defined in ``text`` that print an estimate mark."""
    bodies = macro_bodies(text)
    return Marks(closure(bodies, marks), closure(bodies, has_mark))


def has_mark(math: str, names: Container[str]) -> bool:
    """True when ``math`` has an estimate mark, on an outcome or not."""
    return any(m.group(1) in names for m in COMMAND_RE.finditer(math))


def marks(math: str, names: Container[str]) -> List[int]:
    """Where ``math`` has an estimate mark that is not on an outcome."""
    return [m.start() for m in COMMAND_RE.finditer(math)
            if m.group(1) in names
            and not (m.group(1) in PRINTED_MARKS and PREDICTED_RE.match(math, m.end()))]


def group_end(math: str, start: int) -> int:
    """The index just past the bracketed group that opens at ``start``."""
    depth = 0
    for i in range(start, len(math)):
        if math[i] in "{([":
            depth += 1
        elif math[i] in "})]":
            depth -= 1
            if depth == 0:
                return i + 1
    return len(math)


def without_population(math: str) -> str:
    """``math`` without the arguments of its probabilities, expectations and variances."""
    out, pos = [], 0
    for m in POPULATION_RE.finditer(math):
        if m.start() < pos:
            continue
        out.append(math[pos:m.end()])
        pos = m.end()
        while True:
            opens = re.compile(r"\s*(?:_\w|\\paren|\\cb|\\sb|\\left)*\s*(?=[{(\[])").match(math, pos)
            if not opens:
                break
            pos = group_end(math, opens.end())
    return "".join(out) + math[pos:]


def equations(math: str) -> List[Equation]:
    """The equations of one display, each split at its first defining or equals sign.

    A row with nothing left of its sign, or with no sign, goes on with the one before.
    """
    found: List[Equation] = []
    for row in ROW_RE.split(math):
        definer = base.DEFINER_RE.search(row)
        equals = base.top_level_equals(row)
        cut = (definer.span() if definer
               else (equals[0], equals[0] + 1) if equals else None)
        left = row[:cut[0]] if cut else ""
        if cut and OPTIONAL_LEFT_RE.sub("", left, count=1).strip():
            found.append(Equation(left, row[cut[1]:]))
        elif found:
            found[-1] = Equation(found[-1].left, found[-1].right + " " + row)
    return found


def starts_with_mark(left: str, names: Container[str]) -> bool:
    """True when the symbol that ``left`` defines carries an estimate mark."""
    opening = OPTIONAL_LEFT_RE.match(left)
    assert opening is not None  # the pattern matches the empty string
    return opening.end() in marks(left, names)


def from_data(title_and_text: str) -> bool:
    """True when the title or the sentence of the first bold term names a data quantity."""
    text = diffscope.strip_links(title_and_text).strip()
    title = base.HEADING_RE.match(text)
    prose = text[title.end():] if title else text
    term = base.BOLD_RE.search(prose)
    before = [m.end() for m in base.SENTENCE_END_RE.finditer(prose, 0, term.start() if term else 0)]
    sentence = defining_text(prose)[before[-1] if before else 0:]
    heading = title.group(0) if title else ""
    return bool(TEST_TITLE_RE.match(heading) or DATA_WORD_RE.search(heading + " " + sentence))


def defining_text(text: str) -> str:
    """The div's text up to the end of the sentence that holds its first bold term."""
    prose = base.HEADING_RE.sub("", text).strip()
    term = base.BOLD_RE.search(prose)
    stop = base.SENTENCE_END_RE.search(prose, term.end() if term else 0)
    return prose[:stop.start()] if stop else prose


def names_estimand(ident: str, text: str) -> bool:
    """True when the defining sentence links a definition that can be the estimand."""
    opening = defining_text(text)
    found = {LINK_ID_RE.search(m.group(0)).group(0)
             for pattern in (links.DEF_REF_RE, links.DEF_LINK_RE)
             for m in pattern.finditer(opening)}
    return bool(found - GENERIC_IDS - {ident})


def reasons(ident: str, text: str, names: Marks) -> List[str]:
    """What is wrong with a definition whose visible text is ``text``."""
    shown = [eq for math in base.displays(text) for eq in equations(math)]
    out: List[str] = []
    if not from_data(text) and any(
            not has_mark(eq.left, names.hats)
            and marks(without_population(eq.right), names.estimates)
            for eq in shown):
        out.append("a symbol with no estimate mark is set equal to an estimate. Define the "
                   "population quantity here, and its estimate in a definition of its own")
    # The definition of "estimate" itself has no one estimand to name.
    if (ident not in GENERIC_IDS and any(starts_with_mark(eq.left, names.estimates) for eq in shown)
            and not names_estimand(ident, text)):
        out.append("the defining sentence of an estimate links no definition of what it "
                   "estimates. Link the estimand there")
    return out


def faults(path: str, lines: List[str], names: Marks
           ) -> Iterator[Tuple[int, int, Finding]]:
    """Each faulty definition of the file, as ``base.new_faults`` takes it."""
    for d in base.find_divs(lines):
        if any(ALLOW_RE.search(line) for line in d.body):
            continue
        why = reasons(d.ident, base.strip_fences(d.body), names)
        if why:
            yield d.start, d.end, Finding(
                path, d.start + 1,
                f"#{d.ident}: {'; and '.join(why)} (heuristic). Or say why the definition "
                f"is right with <!-- estimand-ok: reason --> in it.")


def scan_file(lines: List[str], names: Marks) -> List[str]:
    """The message for each faulty definition of a file, whatever the diff touched."""
    return [finding.message for _start, _end, finding in faults("", lines, names)]


def read_mark_names() -> Marks:
    """The mark names of the repository's own macros file, when it has one."""
    lines = diffscope.read_lines(MACROS_FILE) if os.path.isfile(MACROS_FILE) else None
    if lines is None:
        print(f"No {MACROS_FILE} here, so only \\est, \\Est, \\hat and \\widehat "
              "count as estimate marks.")
    return mark_names("\n".join(lines or []))


class Report(NamedTuple):
    findings: List[Finding]
    skipped: bool


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
    names = read_mark_names()

    def find(path: str, lines: List[str]) -> Iterator[Tuple[int, int, Finding]]:
        return faults(path, lines, names)

    tracked = diffscope.git_paths(["ls-files", "--", *globs])
    if tracked is None:
        return Report([], True)
    touched: Optional[Dict[str, Set[int]]] = None
    carried: Container[str] = ()
    if not whole_tree:
        merge_base = diffscope.run_git(["merge-base", base_ref, "HEAD"]) if base_ref else None
        if not merge_base or not merge_base.strip():
            return Report([], True)
        diff = diffscope.run_git([*links.engine.GIT_DIFF_ARGS, merge_base.strip(), "--", *globs])
        if diff is None:
            return Report([], True)
        touched = base.parse_diff(diff)
        carried = base.carried_over(merge_base.strip(), globs, ignores, find)
    findings: List[Finding] = []
    for rel in tracked:
        if diffscope.ignored(rel, ignores) or (touched is not None and not touched.get(rel)):
            continue
        content = diffscope.read_lines(rel)
        if content is not None:
            findings.extend(base.new_faults(
                find(rel, content), content, None if touched is None else touched[rel], carried))
    return Report(sorted(findings), False)


def main() -> int:
    env = os.environ
    base_ref = env.get("ESTIMAND_DEFINITIONS_BASE_REF", "").strip()
    globs = env.get("ESTIMAND_DEFINITIONS_GLOBS", "").split() or [DEFAULT_GLOBS]
    ignores = diffscope.compile_ignores(
        diffscope.split_list(env.get("ESTIMAND_DEFINITIONS_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("ESTIMAND_DEFINITIONS_FAIL", _DEFAULT_FAIL)
    report = run_check(base_ref, globs, ignores,
                       diffscope.env_flag("ESTIMAND_DEFINITIONS_WHOLE_TREE", False))
    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the estimand-definitions "
              f"check for this run ({reason}; not falling back to a whole-tree scan).")
        return 0
    for f in report.findings:
        print(f"::{'error' if fail else 'warning'} file={diffscope.escape_property(f.path)},"
              f"line={f.line}::{f.message}")
    if not report.findings:
        print("Every touched definition keeps an estimate apart from what it estimates.")
        return 0
    print(f"\n{len(report.findings)} definition(s) mix an estimate with what it estimates, "
          "or do not name it.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
