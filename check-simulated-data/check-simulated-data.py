#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""
Flag an example or exercise whose dataset comes from a random generator.

psw's rule (Ezra, 2026-11-15): "unless we're doing a simulation study, let's
prefer real data over simulated data for data analysis examples and exercises"
(gha#2025). Outside a simulation study, a reader learns more from a dataset
someone collected than from draws of a known distribution.

A unit is an ``#exm-`` or ``#exr-`` div, with any solution or proof div right
after it. The check flags a unit whose code

- builds a data frame (``data.frame()``, ``tibble()``, ``DataFrame()``) from a
  random draw, or from a variable that the unit assigned a draw; or
- adds a drawn column (``mutate()``, ``.assign()``, ``d$y <- rnorm(n)``) to a
  data frame the unit builds.

A random draw alone is not flagged, since a split, a bootstrap, and a sampling
demonstration all need one. These units pass too:

- one that reads a dataset (``read_csv()``, ``data()``, ``load_iris()``,
  ``palmerpenguins::penguins``), or names a dataset R ships;
- one whose text or code says it is about simulation or resampling, as in
  "simulation study", "Monte Carlo", "bootstrap", or "sampling distribution";
- a draw inside a loop, a function body, or ``replicate()`` and its kin.

An allow comment in the unit, or on the line before it, needs its reason:
``<!-- check-simulated-data: allow: <reason> -->``.

The diff model, masking, and reporting are ``check-write-idiom``'s engine. A
unit is in scope when a pull request adds any of its lines.

``content-checks`` runs this check as a no-op, because a caller's
``annotation-gate`` turns a warning into a failure, and the false-alarm rate
is not measured yet. A repository opts in with its own caller.

Configuration (environment variables, set by the composite action):
  CSD_BASE_REF      Git ref/SHA to diff against. Empty => skip.
  CSD_WHOLE_TREE    "true" => scan every matching file in full.
  CSD_GLOBS         Space-separated git pathspecs (default: *.qmd *.Rmd).
  CSD_PATHS_IGNORE  Comma/newline-separated globs to skip.
  CSD_FAIL          "true" => exit 1 on findings; default "false" (warn only).
"""

import bisect
import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

_ROOT = Path(__file__).resolve().parent.parent


def _load_sibling(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_csd", _ROOT / name / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


engine = _load_sibling("check-write-idiom")
divs = _load_sibling("check-one-div-per-subfile")
legend = _load_sibling("check-legend-position")

DEFAULT_GLOBS = "*.qmd *.Rmd"
_DEFAULT_FAIL = False
ALLOW_RE = re.compile(r"check-simulated-data:\s*allow:\s*(?!-->|\*/)\S")

UNIT_RE = re.compile(r"#(?:exm|exr)-")
SPAN_LIMIT = 3000  # the most characters read inside one statement or call
STRING_RE = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'")
BRACKET_RE = re.compile(r"[()\[\]{}]")
STOP_RE = re.compile(r"[()\[\]{}\n]")
NAME_RE = re.compile(r"(?<![\w.$])([A-Za-z_][\w.]*)(?![\w.(]|\s*=(?!=))")

R_DRAWS = ("norm|unif|binom|pois|exp|gamma|beta|t|chisq|f|geom|hyper|nbinom|logis|lnorm|weibull|cauchy"
           "|multinom|bern|bernoulli|mvnorm|mvn|laplace|dirichlet")
PY_DRAWS = ("normal|standard_normal|multivariate_normal|lognormal|uniform|binomial|negative_binomial|poisson"
            "|exponential|gamma|beta|standard_t|chisquare|f|geometric|logistic|weibull|multinomial|integers"
            "|randint|random|random_sample|rand|randn|gauss|laplace|dirichlet")
DRAW_RE = re.compile(
    rf"(?<![\w.])(?:r(?:{R_DRAWS})|mvrnorm|make_(?:regression|classification|blobs|moons|circles)|randn?)\("
    rf"|(?:(?<![\w.])rng|\brandom|\bgen|\bgenerator|\brandom_state)\.(?:{PY_DRAWS})\("
    r"|\.rvs\(")
FRAME_RE = re.compile(r"(?<![\w.])(?:data\.frame|tibble|data\.table|(?:pd\.|pl\.|pandas\.|polars\.)?DataFrame)\(")
ADD_RE = re.compile(r"(?<![\w.])(?:mutate|transform|cbind|bind_cols)\(|\.(?:assign|with_columns)\(")
COLUMN_RE = re.compile(r"^[ \t]*([A-Za-z_]\w*(?:\.\w+)*?)(?:\$[\w.]+|\.[!\w]+|(?:\.i?loc)?\[{1,2}[^\]\n]{1,60}\]{1,2})[ \t]*(?:<-|\.?=(?!=))", re.M)
ASSIGN_RE = re.compile(r"^[ \t]*([A-Za-z_][\w.]*)[ \t]*(?:<-|\.?=(?!=))", re.M)
SPLIT_RE = re.compile(r"\s*[<>]")  # `runif(n) < 0.8` marks a random split, not data
CONTINUED_RE = re.compile(r"(?:[-+*/,~=|&<]|%[^%\s]*%|\|>)[ \t]*$")

REPEAT_CALL_RE = re.compile(
    r"(?<![\w.])(?:replicate|rerun|map\w*|future_\w+|[slvmt]apply|crossing|expand_grid|function|lambda)[ \t]*\(")
BLOCK_RE = re.compile(r"(?<![\w.])(?:function|for|while)[ \t]*\(|\\\(")
PY_BLOCK_RE = re.compile(r"^([ \t]*)(?:def|for|while)\b[^\n]*:[ \t]*$")
JL_BLOCK_RE = re.compile(r"^([ \t]*)(?:function|for|while)\b[^\n(]*(?:\([^\n]*\))?[ \t]*$")
COMPREHENSION_RE = re.compile(r"\bfor\s+[\w, ]+\s+in\b")

SHIPPED = ("mtcars|iris|penguins|diamonds|mpg|airquality|ToothGrowth|ChickWeight|PlantGrowth|faithful"
           "|warpbreaks|women|cars|economics|starwars|storms|flights|gapminder|USArrests|InsectSprays|swiss")
READ_RE = re.compile(
    r"\bread(?:_|\.|RDS|r::)[\w.]*|\breadRDS\(|\bCSV\.(?:read|File)\(|(?<![\w.$])(?:data|load)\(|\.dataset\("
    r"|\b(?:load|fetch|get)_(?:\w*data\w*|iris|wine|diabetes|digits|breast_cancer|openml|california_housing|penguins)\("
    r"|\bget_rdataset\(|\bload_pandas\(|\bdbGetQuery\("
    r"|(?<![\w.])[A-Za-z][\w.]*::[A-Za-z][\w.]*(?![\w.(])"
    rf"|(?<![\w.$])(?:{SHIPPED})(?![\w.(]|\s*(?:<-|=(?!=)))")
STUDY_RE = re.compile(
    r"\bsimulation[- ]stud|\bmonte[- ]carlo|\bbootstrap|\bresampl|\bpermutation[- ]test|\bsampling[- ]distribution"
    r"|\bcentral[- ]limit|\blaw[- ]of[- ]large|\bcoverage[- ]prob|\brandom[- ]walk|\btype[- ]i{1,2}[- ]error"
    r"|\brandom[- ]number|\bdraws from\b", re.I)

MESSAGE = ("This {kind} builds its dataset from random draws (`{draw}`). Unless it is about simulation, "
           "use a real dataset, so the reader analyzes data that someone collected. "
           "For an exception, say why in a '<!-- check-simulated-data: allow: <reason> -->' comment.")


class Unit(NamedTuple):
    first: int  # 1-based lines of the div and the solution after it
    last: int
    kind: str


class Finding(NamedTuple):
    line: int
    kind: str
    draw: str
    first: int
    last: int


def read_page(lines: List[str]) -> Tuple[List[Unit], List[str]]:
    """The page's example and exercise units, and its code by line.

    A line outside an executable chunk is "" in the code list.
    """
    code = [""] * len(lines)
    for first, block in legend.blocks(lines, "page.qmd"):
        code[first - 1:first - 1 + len(block)] = block
    units: List[Unit] = []
    opened: List[int] = []  # the unit's line for each open div, or 0
    fence = ""
    in_comment = False
    joined = 0  # the depth at which a solution right after still belongs, plus 1
    for number, line in enumerate(lines, 1):
        if not fence:
            line, in_comment = divs.strip_comments(line, in_comment)
        mark = divs.FENCE_RE.match(line)
        if fence:
            if mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
                fence = ""
            continue
        if not line.strip():
            continue
        div = divs.DIV_RE.match(line)
        after, joined = joined, 0
        if mark and "`" not in mark.group(2):
            fence = mark.group(1)
        elif div and div.group(2):
            attrs = divs.QUOTED_RE.sub('""', div.group(2))
            start = 0
            if not any(opened):
                if UNIT_RE.search(attrs):
                    start = number
                    units.append(Unit(number, number, "example" if "#exm-" in attrs else "exercise"))
                elif after == len(opened) + 1 and divs.ATTACHED_RE.search(attrs):
                    start = units[-1].first
            opened.append(start)
        elif div and opened:
            if opened.pop():
                units[-1] = units[-1]._replace(last=number)
                joined = len(opened) + 1
    if any(opened):  # an unclosed div runs to the end of the page
        units[-1] = units[-1]._replace(last=len(lines))
    return units, code


class Code(NamedTuple):
    """A unit's code, with the offset of the bracket that closes each opening one."""
    text: str
    closers: Dict[int, int]

    def end(self, start: int) -> int:
        """Where the call or index whose bracket is just before ``start`` ends."""
        return self.closers.get(start - 1, len(self.text))


def read_code(text: str) -> Code:
    """The code with its strings emptied and its brackets paired."""
    text = STRING_RE.sub(lambda m: '"' + " " * (len(m.group()) - 2) + '"', text)
    closers: Dict[int, int] = {}
    opened: List[int] = []
    for m in BRACKET_RE.finditer(text):
        if m.group() in "([{":
            opened.append(m.start())
        elif opened:
            closers[opened.pop()] = m.start()
    return Code(text, closers)


def blank(text: str, spans: List[Tuple[int, int]]) -> str:
    """``text`` with the spans replaced by spaces, its line breaks kept."""
    parts, at = [], 0
    for start, end in sorted(spans):
        if end > at:
            start = max(start, at)
            parts += [text[at:start], re.sub(r"[^\n]", " ", text[start:end])]
            at = end
    return "".join(parts) + text[at:]


def without_repeats(code: Code) -> Code:
    """``code`` with loops, function bodies, and repeated calls blanked."""
    text = code.text
    spans = [(m.end(), code.end(m.end())) for m in REPEAT_CALL_RE.finditer(text)]
    for m in BLOCK_RE.finditer(text):
        after = code.end(m.end()) + 1
        body = re.compile(r"\s*\{").match(text, after)
        line_end = text.find("\n", after)
        spans.append((after, code.end(body.end()) if body else line_end if line_end >= 0 else len(text)))
    for m in re.finditer(r"\[", text):
        end = code.end(m.end())
        if COMPREHENSION_RE.search(text, m.end(), min(end, m.end() + SPAN_LIMIT)):
            spans.append((m.end(), end))
    lines = blank(text, spans).split("\n")
    indent: Optional[int] = None
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        depth = len(line) - len(line.lstrip())
        if indent is not None and depth > indent:
            lines[i] = " " * len(line)
            continue
        indent = depth if PY_BLOCK_RE.match(line) or JL_BLOCK_RE.match(line) else None
    return Code("\n".join(lines), code.closers)


def statement_end(code: Code, start: int) -> int:
    """Where the statement ends whose right-hand side starts at ``start``."""
    at = begin = re.compile(r"\s*").match(code.text, start).end()
    limit = min(len(code.text), begin + SPAN_LIMIT)
    while at < limit:
        m = STOP_RE.search(code.text, at, limit)
        if not m:
            return limit
        if m.group() in "([{":
            at = code.end(m.end()) + 1
        elif m.group() == "\n" and CONTINUED_RE.search(code.text[max(begin, m.start() - 80):m.start()]):
            at = m.end()
        else:
            return m.start()
    return limit


def own_names(code: Code, start: int, end: int) -> Set[str]:
    """The variables that a call takes as arguments, not inside other calls."""
    kept, end = [], min(end, start + SPAN_LIMIT)
    while start < end:
        m = re.compile(r"\(").search(code.text, start, end)
        kept.append(code.text[start:m.end() if m else end])
        start = code.end(m.end()) if m else end
    return set(NAME_RE.findall("".join(kept)))


def simulated(source: str) -> Optional[Tuple[int, str]]:
    """``(offset, draw)`` of the first draw that a data frame is built from."""
    code = without_repeats(read_code(source))
    frames = [m.end() for m in FRAME_RE.finditer(code.text)]
    draws = [(m.start(), m.group()) for m in DRAW_RE.finditer(code.text)
             if not SPLIT_RE.match(code.text, code.end(m.end()) + 1)]
    if not frames or not draws:
        return None

    def first_draw(start: int, end: int) -> Optional[Tuple[int, str]]:
        at = bisect.bisect_left(draws, (start, ""))
        return draws[at] if at < len(draws) and draws[at][0] < end else None

    drawn, built = {}, set()
    for m in ASSIGN_RE.finditer(code.text):
        end = statement_end(code, m.end())
        draw = first_draw(m.end(), end)
        if bisect.bisect(frames, end) > bisect.bisect(frames, m.end()):
            built.add(m.group(1))
        elif draw:
            drawn[m.group(1)] = (m.start(1), draw[1])
    hits = []
    for start in frames + [m.end() for m in ADD_RE.finditer(code.text)]:
        end = code.end(start)
        hits.append(first_draw(start, end))
        hits += [drawn[name] for name in own_names(code, start, end) if name in drawn]
    hits += [first_draw(m.start(), statement_end(code, m.end())) for m in COLUMN_RE.finditer(code.text)
             if m.group(1) in built]
    return min((hit for hit in hits if hit), default=None)


def find_all(lines: List[str]) -> List[Finding]:
    """Every example or exercise whose dataset is simulated."""
    units, code = read_page(lines)
    found = []
    for unit in units:
        text = "\n".join(lines[unit.first - 1:unit.last])
        unit_code = "\n".join(code[unit.first - 1:unit.last])
        hit = simulated(unit_code)
        if (not hit or READ_RE.search(unit_code) or STUDY_RE.search(text)
                or ALLOW_RE.search("\n".join(lines[max(0, unit.first - 2):unit.last]))):
            continue
        line = unit.first + unit_code.count("\n", 0, hit[0])
        found.append(Finding(line, unit.kind, hit[1] + ")", unit.first, unit.last))
    return found


def scan_file(lines: List[str], keep: Optional[Set[int]]) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)``; ``keep`` holds the added lines."""
    return [f for f in find_all(lines)
            if keep is None or keep.intersection(range(f.first, f.last + 1))], len(lines)


scan_file.wants_scope = True


def format_message(finding: Finding) -> str:
    return MESSAGE.format(kind=finding.kind, draw=finding.draw)


def main() -> int:
    if os.environ.get("CONTENT_CHECKS_BUNDLE") == "true":
        print("This check needs its own caller until its false-alarm rate is measured.")
        return 0
    os.environ.setdefault("CSD_GLOBS", DEFAULT_GLOBS)
    return engine.main(
        scan=scan_file, prefix="CSD_", name="simulated-data",
        clean="No example or exercise builds its dataset from random draws.",
        summary="build a dataset from random draws.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
