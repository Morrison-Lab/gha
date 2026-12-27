#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag literal Latin and Greek letters in math, where a semantic macro belongs.

The lab's rule (Morrison-Lab/gha#1077, check 1): every math symbol is a
semantic macro from ``Morrison-Lab/macros`` (``\outvar``, ``\predvar``,
``\param``, ...). No literal letter appears in math outside a passage about the
notation itself, except a one-off with no semantic category.

What is flagged, inside inline ``$...$`` and display ``$$...$$`` (and
``\begin{equation|align|...}``) math of ``.qmd``/``.md``/``.Rmd`` files:

- a standalone single Latin letter, that is, a maximal run of exactly one ASCII
  letter that is not part of a ``\command`` name, such as the ``y`` in
  ``$y_i$``;
- any Greek command (``\alpha`` ... ``\omega``, ``\varepsilon``, ``\varphi``,
  capitals such as ``\Gamma``) and any literal Greek character.

What is not flagged:

- the argument of a text-like command: ``\text``, ``\textrm``, ``\mathrm``,
  ``\operatorname``, ``\mbox`` and their relatives; ``\mathbb`` (set and
  operator names, which ``check-raw-math`` covers); and reference-like
  commands (``\label``, ``\tag``, ``\eqref``, ``\begin``, ``\end``, ...);
- runs of two or more letters (``\sin`` written without a backslash is a
  different mistake, and ``x y`` written as ``xy`` is not a *single* letter);
- code fences, code spans, HTML comments and YAML front matter; the one
  exception is the log-odds rule, which also reads the label strings of a plot
  inside a code chunk (``labs()``, ``xlab()``, ``set_xlabel()``, ``label=`` and
  the like, across lines, with comments skipped);
- any ``::: {.notation}`` div (a passage that discusses the notation itself,
  where a literal letter is the point);
- a blockquote paragraph that opens with a cross mark (a counter-example of
  what not to write), or a cross-mark line that follows a check-mark
  paragraph, up to the next empty ``>`` line, a line that opens with a check
  mark, a change of quote nesting depth, or a non-quote line;
- macro definitions (a math span that opens with ``\newcommand``, ``\def``, and
  the like), which are check 2's concern;
- a line carrying, or following, ``<!-- check-literal-math-letters: allow -->``
  (which may sit alone on a blockquote line), and a file carrying
  ``<!-- check-literal-math-letters: ignore-file -->``.

Strict by design: there is no allow-list for indices or dummy variables. The
rule says to find the category first, and the false-positive rate is measured
rather than assumed (see the reference page).

Design notes, in the model of ``check-new-line-breaks``:

- **Diff-scoped by default.** Only lines *added* since ``LML_BASE_REF`` are
  reported, so a corpus that already carries literal letters is not reflagged
  on every unrelated edit. The whole file is parsed (a display block opens on
  one line and its letters sit on the next), and only findings on added lines
  are kept. An added line whose exact text was also deleted in the same diff is
  treated as moved, not new.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed (a shallow clone), the check skips with a warning. It never falls
  back to a whole-tree scan, which would reflag all pre-existing letters.
  ``LML_WHOLE_TREE=true`` asks for the whole tree explicitly.
- **Working-tree-aware.** The diff is taken from the merge base to the working
  tree, so a staged or unstaged edit is examined too. In CI the tree is clean
  and this is the same as committed content. A brand new untracked file is
  invisible to ``git diff``; stage it to have it examined.
- **Warn-only by default** (``LML_FAIL`` defaults to false).
- **The search space is reported.** Every run prints how many files, added
  lines and math spans it examined, so zero examined reads differently from
  examined and clean.

Configuration (environment variables, set by the composite action):
  LML_BASE_REF      Git ref/SHA to diff against. Empty and not whole-tree =>
                    skip the check.
  LML_GLOBS         Space-separated git pathspecs (default: '*.qmd *.md *.Rmd').
  LML_PATHS_IGNORE  Comma/newline-separated glob patterns (relative paths) to
                    skip. Supports ``*``, ``?`` and recursive ``**``.
  LML_FAIL          "true" => exit 1 on a finding; default "false" => annotate
                    with warnings only.
  LML_WHOLE_TREE    "true" => scan every tracked matching file in full.
  LML_LETTERS       Space-separated letters or Greek commands (``J``,
                    ``\theta``). When set, only these are flagged, in either
                    mode, so a caller can block one letter whose macro is
                    certain (``J`` for ``\objfn``) without the noise of the
                    rest. Deprecated macros are still flagged.
  LML_WRAPPERS      Space-separated generic wrapper macros (``\vecf \vec``).
                    A direct use of one in math is flagged in either mode,
                    and whatever ``LML_LETTERS`` says, because it means the
                    writer typed ``\vecf{z}`` where a semantic macro such as
                    ``\vdesign`` belongs (Morrison-Lab/lds#2881).
  LML_ROLES         "true" => also warn about a parameter written with a Latin
                    letter and a prediction written with a model macro, in
                    every mode. Never fails. See ``symbol_roles.py``.
"""

import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402
import symbol_roles  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd *.md *.Rmd"
_DEFAULT_FAIL = False

# -- Rule tables -------------------------------------------------------------

_GREEK_LOWER = (
    "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota "
    "kappa varkappa lambda mu nu xi pi varpi rho varrho sigma varsigma tau "
    "upsilon phi varphi chi psi omega"
).split()
_GREEK_UPPER = (
    "Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega"
).split()
GREEK_COMMANDS = frozenset(_GREEK_LOWER + _GREEK_UPPER)

# Commands whose braced argument is not math symbols: text, names, labels.
# The argument is skipped whole, so a letter inside it is never flagged.
SKIP_ARG_COMMANDS = frozenset({
    "text", "textrm", "textbf", "textit", "textsf", "texttt", "textnormal",
    "textup", "textsc", "mbox", "hbox", "operatorname", "mathrm", "mathsf",
    "mathtt", "mathbb", "mathbbm", "label", "tag", "eqref", "ref", "autoref",
    "cref", "Cref", "begin", "end", "color", "textcolor", "href", "url",
    "cite", "hspace", "vspace", "phantom", "hphantom", "vphantom",
    "cssId", "class", "htmlClass", "bbox", "DeclareMathOperator",
})

# After these, a second braced argument is also not math (the column spec).
SECOND_ARG_ENVIRONMENTS = frozenset({"array", "alignat", "alignedat", "tabular"})

# Commands that open a macro definition: such a span is check 2's concern.
DEFINITION_COMMANDS = ("\\newcommand", "\\renewcommand", "\\providecommand",
                       "\\def", "\\DeclareMathOperator", "\\gdef",
                       "\\let", "\\newenvironment")

# Top-level display environments that open math at the start of a line.
DISPLAY_ENVIRONMENTS = ("equation", "align", "alignat", "gather", "multline",
                        "flalign", "eqnarray")

# Suggested macros, each verified against Morrison-Lab/macros `macros.qmd`
# and `interpretations.tsv` (2026-10-16): \outvar prints y, \Outvar prints Y,
# \predvar prints x, \Predvar prints X, \nobs is `n`, \loss is `L`,
# \param is `\theta`, \regcoef is `\beta`, \noise is `\varepsilon`,
# \mean is `\mu`.
LATIN_SUGGESTIONS = {
    "y": r"\outvar if this is the outcome variable",
    "Y": r"\Outvar if this is the random outcome variable",
    "x": r"\predvar if this is the predictor variable",
    "X": r"\Predvar if this is the random predictor variable, or \mX if this is the predictor matrix, as in X^\top X",
    "n": r"\nobs if this is the number of observations",
    "L": r"\loss if this is the loss function",
    "e": r"\euler (or \e{...} for a power) if this is Euler's number",
    "J": r"\objfn (or \objfnf{...} for its value) if this is an objective or cost function",
}
GREEK_SUGGESTIONS = {
    "theta": r"\param if this is a generic parameter",
    "beta": r"\regcoef if this is a regression coefficient",
    "varepsilon": r"\noise if this is the noise",
    "mu": r"\mean if this is the population mean",
}
# A line that names the log-odds (or logit) and writes it as a bare `z` or
# `F` in math. The course symbol is \logodds (eta); the notes once used `F`
# and `z` for it. `z` and `F` have no suggestion above, so this rule runs in
# both modes (Ezra, 2026-10-26, lds#1411). It is deliberately narrow:
# a letter that is a subscript, superscript, applied function (`F(x)`, `F^{-1}`),
# part of a longer symbol (`x_z`, `z_i`), or inside a `\text{}`/`\mathrm{}`
# argument is skipped, and so is a line that names a Wald statistic, a
# quantile or a test, where `z` and `F` are the standard symbols.
# `\logodds` itself is not context: the boundary and lookbehind exclude it.
LOGODDS_CONTEXT_RE = re.compile(r"(?<!\\)\b(?:log[- ]?odds|logits?)\b", re.IGNORECASE)
LOGODDS_EXEMPT_RE = re.compile(r"\b(?:wald|quantiles?|statistics?|tests?|z-scores?)\b", re.IGNORECASE)
LOGODDS_LETTER_RE = re.compile(r"(?<![\\A-Za-z0-9_^])([zF])(?![A-Za-z0-9_^(])")
LOGODDS_SUFFIX = "[log-odds]"
# A line that names a classification rule or classifier and writes it as a
# bare `c` or `c(...)` in math. The course symbol is \classrule, with
# \classrulef{x} for the predicted class (Ezra, 2026-12-06, macros#490).
# Unlike the log-odds rule, an applied `c(x)` is flagged, since the call is
# the usual way the rule is written; a subscripted or superscripted `c`
# (`c_k`, `c^2`) and a `c` inside a longer symbol are not. Its tokens survive
# LML_LETTERS (see _kept), so a letters-only caller such as lds still gets it.
CLASSRULE_CONTEXT_RE = re.compile(r"(?<!\\)\b(?:classification rules?|classifiers?|decision rules?)\b", re.IGNORECASE)
CLASSRULE_LETTER_RE = re.compile(r"(?<![\\A-Za-z0-9_^])(c)(?![A-Za-z0-9_^])")
CLASSRULE_SUFFIX = "[classification-rule]"
# The label strings of a plot in a code chunk: the strings inside ggplot2's
# labs(), xlab(), ylab(), ggtitle(), expression() and scale_*(), matplotlib's
# set_xlabel(), set_ylabel(), set_title() and legend(), and the value of a
# ``label``, ``subtitle``, ``caption``, ``title``, ``xlab``, ``ylab``, ``main``
# or ``sub`` argument (base R plot() and plotly layout() included).
# Only strings are read; a bare symbol in ``expression(paste("Log-odds ", z))``
# is not.
LABEL_CALLS = frozenset({
    "labs", "xlab", "ylab", "ggtitle", "expression",
    "set_xlabel", "set_ylabel", "set_title", "legend",
})
LABEL_ARGS = frozenset({
    "label", "subtitle", "caption", "title", "xlab", "ylab", "main", "sub",
})
# Calls whose ``label``, ``title`` and similar arguments are plot text.  Any
# other call (``data.frame(label = ...)``, ``tibble(title = ...)``) is not.
PLOT_CALLS = frozenset({
    "plot", "title", "mtext", "axis", "text", "annotate", "legend", "layout",
    "update_layout", "update_xaxes", "update_yaxes", "guides", "guide_legend",
    "guide_colorbar", "guide_colourbar", "figure", "subplots", "suptitle",
    "annotate_figure", "text_box", "bar", "barh", "scatter", "hist", "errorbar",
})
CODE_WORD_RE = re.compile(r"[\w.$@]+")
CODE_ARG_NAME_RE = re.compile(r"(?<![\w.$@])([A-Za-z_]\w*)\s*$")
CODE_BRACES_RE = re.compile(r"\{[^{}]*\}")  # an f-string field is a value
CODE_ESCAPED_QUOTE_RE = re.compile(r"\\([\"'\\])")
CODE_ALLOW_RE = re.compile(r"check-literal-math-letters: allow")


def _blank_text_args(seg: str) -> str:
    """``seg`` with the braced argument of each text-like command blanked."""
    out: List[str] = []
    i, n = 0, len(seg)
    while i < n:
        m = re.compile(r"\\([A-Za-z]+)\*?").match(seg, i)
        if m and m.group(1) in SKIP_ARG_COMMANDS:
            j = _skip_group(seg, m.end())
            out.append(" " * (j - i))
            i = j
        else:
            out.append(seg[i])
            i += 1
    return "".join(out)
# Literal Greek characters map to the command they spell.
UNICODE_GREEK = {
    "\u03b1": "alpha", "\u03b2": "beta", "\u03b3": "gamma", "\u03b4": "delta", "\u03b5": "varepsilon",
    "\u03b6": "zeta", "\u03b7": "eta", "\u03b8": "theta", "\u03b9": "iota", "\u03ba": "kappa",
    "\u03bb": "lambda", "\u03bc": "mu", "\u03bd": "nu", "\u03be": "xi", "\u03c0": "pi", "\u03c1": "rho",
    "\u03c3": "sigma", "\u03c4": "tau", "\u03c5": "upsilon", "\u03c6": "phi", "\u03c7": "chi",
    "\u03c8": "psi", "\u03c9": "omega", "\u0393": "Gamma", "\u0394": "Delta", "\u0398": "Theta",
    "\u039b": "Lambda", "\u039e": "Xi", "\u03a0": "Pi", "\u03a3": "Sigma", "\u03a6": "Phi",
    "\u03a8": "Psi", "\u03a9": "Omega", "\u03a5": "Upsilon",
    "\u03d5": "varphi", "\u03f5": "epsilon", "\u03d1": "vartheta",
    "\u03c2": "varsigma", "\u03f0": "varkappa", "\u03f1": "varrho",
    "\u03d6": "varpi",
}

# Precise mode (gha#1159): flag only a Latin or Greek letter that has a
# suggestion above, not every single letter, so index letters such as `k` and
# `p` pass. Off by default; set by LML_MODE=known.
KNOWN_ONLY = False

# Letters-only mode: when non-empty, only these tokens (``J``, ``\theta``)
# are reported, whatever the mode; deprecated macros still are. Set by
# LML_LETTERS.
ONLY_LETTERS: Set[str] = set()

# Macros the library marks "deprecated, use \x" in interpretations.tsv:
# name (no backslash) -> what to use instead (with backslash). Loaded from
# LML_DEPRECATED_FILES; a use of one is flagged in either mode.
DEPRECATED: Dict[str, str] = {}
# The file read when a caller names none. A repository without it has no macro
# library, so its absence is a log line and not a warning.
DEFAULT_DEPRECATED_FILE = "latex-macros/interpretations.tsv"
# The whole instruction, since a name such as \eps has one replacement per meaning.
DEPRECATED_RE = re.compile(r"deprecated,\s*use\s+(\\[A-Za-z]+[^;\t\n]*)")

# Generic notation wrappers (``\vecf``, ``\vec``): macros that only mark a
# symbol's type, so a direct use in content means no semantic macro names the
# quantity. Names without the backslash, from LML_WRAPPERS; a use of one is
# flagged in either mode, as a deprecated macro is.
WRAPPERS: Set[str] = set()

# Whether the two trial rules of symbol_roles run. Set by LML_ROLES.
ROLES = False

# What the macros file named by LML_MACROS_FILE defines (gha#2562, gha#2538).
# LETTER_MACROS: a token (``x``, ``\\theta``) -> the argument-free macros that
# print it. OPERATOR_MACROS: a letter -> the macros that print it as an operator
# in blackboard bold and take the arguments (``H`` -> ``\\entropyf{...}``), or,
# for a letter with none, the argument-free ones (``f`` -> ``\\pdf``).
# MEANINGS: a macro -> its row in the interpretations.tsv beside the file.
LETTER_MACROS: Dict[str, List[str]] = {}
OPERATOR_MACROS: Dict[str, List[str]] = {}
MEANINGS: Dict[str, str] = {}
# The letters whose use as an operator (``H(p, q)``) is flagged in every mode,
# from LML_OPERATORS.
OPERATORS: Set[str] = set()
OPERATOR_SUFFIX = "[operator]"
# What follows an operator letter: any scripts ("E_{Y}"), then an open bracket.
OPERATOR_CALL_RE = re.compile(
    r"(?:[_^](?:\{[^{}]*\}|\\[A-Za-z]+|\w))*\s*(?:\\(?:[bB]igg?l?|left)\s*)?"
    r"(?:[(\[]|\\\{|\\(?:paren|sb|cb|pt)\s*\{)")
BLACKBOARD_BEFORE_RE = re.compile(r"\\mathbbm?\s*$")
MACRO_DEF_RE = re.compile(
    r"^\s*(?:\\def\s*\\(\w+)|\\(?:provide|new|renew)command\*?\{?\\(\w+)\}?(?:\[(\d)\])?)\s*\{(.*)\}\s*$")
BLACKBOARD_RE = re.compile(r"\\(?:distop|mathbbm?)\{([A-Za-z])\}")
MAX_CANDIDATES = 6
MAX_MEANING = 70  # characters

GENERIC_ADVICE = (
    "use the semantic macro for this quantity (see interpretations.tsv in "
    "Morrison-Lab/macros), or put a passage about the notation itself in a "
    "::: {.notation} div"
)

# -- Parsing -----------------------------------------------------------------

# A fence may sit in a blockquote or a list item, at any indent.
FENCE_RE = re.compile(
    r"^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(`{3,}|~{3,})(.*)$"
)
DIV_RE = re.compile(r"^ {0,3}(:{3,})\s*(.*?)\s*:*\s*$")
ENV_BEGIN_RE = re.compile(
    r"^\s*\\begin\{(" + "|".join(DISPLAY_ENVIRONMENTS) + r")\*?\}"
)
INLINE_MATH_RE = re.compile(r"(?<![\\$])\$(?![\s$])(.+?)(?<![\s\\$])\$(?!\d)")
# A blockquote paragraph that opens with the cross mark is a counter-example of
# what not to write, so its raw letters are the point and are never flagged.
QUOTE_RE = re.compile(r"^\s*((?:>\s*)+)(.*)$")
BAD_EXAMPLE_MARK = "❌"
GOOD_EXAMPLE_MARK = "✅"
NOTATION_CLASS_RE = re.compile(r"(?:^|[\s{])\.?notation(?=[\s}]|$)")
# Anchored to the whole line, so a directive quoted in prose or a code span
# is not obeyed.
DIRECTIVE_RE = re.compile(
    r"^\s*<!--\s*check-literal-math-letters:\s*([a-z-]+)(?:\s*:.*?)?\s*-->\s*$"
)
# An `allow` directive may also sit alone on a blockquote line. Only `allow`:
# a quoted `ignore-file` is still not obeyed, so a guide can show it as text.
QUOTED_ALLOW_RE = re.compile(
    r"^\s*(?:>\s*)+<!--\s*check-literal-math-letters:\s*allow(?:\s*:.*?)?\s*-->\s*$"
)
QUOTED_RE = re.compile(r"\"[^\"]*\"|'[^']*'")


class Finding(NamedTuple):
    line: int
    tokens: Tuple[str, ...]
    roles: Tuple[str, ...] = ()  # messages of the trial rules, which only warn


class Div(NamedTuple):
    length: int
    notation: bool


def _mask_html_comments(line: str, in_comment: bool) -> Tuple[str, bool]:
    """Blank HTML comment text (possibly spanning lines), keeping the length."""
    out, i, n = [], 0, len(line)
    while i < n:
        if in_comment:
            end = line.find("-->", i)
            if end < 0:
                out.append(" " * (n - i))
                return "".join(out), True
            out.append(" " * (end + 3 - i))
            i, in_comment = end + 3, False
        else:
            start = line.find("<!--", i)
            if start < 0:
                out.append(line[i:])
                break
            out.append(line[i:start])
            i, in_comment = start, True
    return "".join(out), in_comment


def _skip_group(s: str, i: int) -> int:
    """Index after the balanced ``{...}`` group starting at or after ``i``."""
    n = len(s)
    while i < n and s[i] in " \t":
        i += 1
    if i >= n or s[i] != "{":
        return i
    depth = 0
    while i < n:
        if s[i] == "\\":
            i += 2
            continue
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def scan_math(text: str) -> List[str]:
    """Literal letters in one math span, in order, as display tokens.

    A Latin letter is its own token (``y``); a Greek letter is its command
    (``\\theta``).
    """
    stripped = text.lstrip()
    if stripped.startswith(DEFINITION_COMMANDS):
        return []
    tokens: List[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            j = i + 1
            while j < n and text[j].isascii() and text[j].isalpha():
                j += 1
            name = text[i + 1:j]
            if not name:
                i += 2  # `\,` `\\` `\{` and the like
                continue
            if name in GREEK_COMMANDS:
                if not KNOWN_ONLY or name in GREEK_SUGGESTIONS:
                    tokens.append("\\" + name)
            elif name in DEPRECATED or name in WRAPPERS:
                tokens.append("\\" + name)
            if name in SKIP_ARG_COMMANDS:
                if j < n and text[j] == "*":
                    j += 1
                env = None
                if name in ("begin", "end"):
                    m = re.match(r"\s*\{([^}]*)\}", text[j:])
                    env = m.group(1) if m else None
                j = _skip_group(text, j)
                if name == "begin" and env in SECOND_ARG_ENVIRONMENTS:
                    j = _skip_group(text, j)
            i = j
        elif c.isascii() and c.isalpha():
            j = i
            while j < n and text[j].isascii() and text[j].isalpha():
                j += 1
            if (j - i == 1 and c in OPERATORS and OPERATOR_CALL_RE.match(text, j)
                    and not BLACKBOARD_BEFORE_RE.search(text[max(0, i - 12):i])):
                tokens.append(c + OPERATOR_SUFFIX)
            elif j - i == 1 and (not KNOWN_ONLY or c in LATIN_SUGGESTIONS):
                tokens.append(c)
            i = j
        elif c in UNICODE_GREEK:
            if not KNOWN_ONLY or UNICODE_GREEK[c] in GREEK_SUGGESTIONS:
                tokens.append("\\" + UNICODE_GREEK[c])
            i += 1
        else:
            i += 1
    return tokens


def load_deprecated(path: str) -> Dict[str, str]:
    """Deprecated macro names from a tab-separated interpretations file.

    A row reads ``\\name<TAB>description``; a description containing
    ``deprecated, use \\other`` marks ``name`` as deprecated in favor of
    ``\\other``. A missing file yields no rules, so the rest of the check still
    runs. It is a warning, except for the default file.
    """
    found: Dict[str, str] = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for row in handle:
                name, _, description = row.partition("\t")
                match = DEPRECATED_RE.search(description)
                if name.startswith("\\") and match:
                    found[name[1:].strip()] = match.group(1).rstrip(" .")
    except OSError:
        level = "" if path == DEFAULT_DEPRECATED_FILE else "::warning::"
        print(f"{level}Could not read the deprecated-macro file '{path}'; "
              f"skipping the deprecated-alias rule.")
    return found


def _printed(name: str, bodies: Dict[str, str]) -> str:
    """The body that an argument-free macro prints once its aliases are followed."""
    seen: Set[str] = set()
    body = "\\" + name
    while body.startswith("\\") and body[1:] in bodies and body not in seen:
        seen.add(body)
        body = bodies[body[1:]]
    return body


def load_macros(path: str) -> None:
    """Fill LETTER_MACROS, OPERATOR_MACROS, and MEANINGS from a macros file.

    A missing file is reported and yields no candidates, so the rest of the
    check still runs.
    """
    lines = diffscope.read_lines(path)
    if lines is None:
        print(f"::warning::Could not read the macros file '{path}'; "
              "the check names no macros from it.")
        return
    bodies: Dict[str, str] = {}
    calls: Dict[str, Tuple[int, str]] = {}
    for line in lines:
        m = MACRO_DEF_RE.match(line)
        if not m:
            continue
        name = m.group(1) or m.group(2)
        if m.group(3):
            calls[name] = (int(m.group(3)), m.group(4).strip("{} "))
        else:
            bodies[name] = m.group(4).strip()
    table = os.path.join(os.path.dirname(path), "interpretations.tsv")
    rows = diffscope.read_lines(table)
    if rows is None:
        print(f"::warning::Could not read '{table}'; the macros are named without their "
              "meanings, and deprecated ones may be among them.")
    for row in rows or []:
        name, _, meaning = row.partition("\t")
        if name.startswith("\\") and meaning:
            MEANINGS[name.strip()] = meaning.strip()
    bare: Dict[str, List[str]] = {}
    for name in bodies:
        printed = _printed(name, bodies)
        if DEPRECATED_RE.search(MEANINGS.get("\\" + name, "")):
            continue
        if re.fullmatch(r"[A-Za-z]", printed) or printed[1:] in GREEK_COMMANDS:
            LETTER_MACROS.setdefault(printed, []).append("\\" + name)
        operator = BLACKBOARD_RE.fullmatch(printed)
        if operator and name + "f" in calls:
            shown = "\\" + name + "f" + "{...}" * calls[name + "f"][0]
            OPERATOR_MACROS.setdefault(operator.group(1), []).append(shown)
        elif operator and not printed.startswith("\\mathbb{"):  # a set, such as the reals
            bare.setdefault(operator.group(1), []).append("\\" + name)
    for name, (count, body) in calls.items():
        # \\E{X} prints its operator itself, with no argument-free macro.
        operator = BLACKBOARD_RE.match(body)
        if operator and re.match(r"\\(?:paren|sb|pt)\b", body[operator.end():]):
            OPERATOR_MACROS.setdefault(operator.group(1), []).append("\\" + name + "{...}" * count)
    for letter, macros in bare.items():
        OPERATOR_MACROS.setdefault(letter, macros)


def _candidates(macros: List[str]) -> str:
    """The macros with their meanings, the ones that have a meaning first."""
    def meaning(macro: str) -> str:
        text = MEANINGS.get(macro.split("{")[0], "")
        text = re.sub(r"\s*\(prints [^()]*\)", "", text)  # the reader sees the letter
        return text if len(text) <= MAX_MEANING else text[:MAX_MEANING].rsplit(" ", 1)[0] + " ..."

    ranked = sorted(macros, key=lambda m: not meaning(m))
    shown = [f"{m} [{meaning(m)}]" if meaning(m) else m for m in ranked[:MAX_CANDIDATES]]
    more = [f"{len(ranked) - MAX_CANDIDATES} more"] if len(ranked) > MAX_CANDIDATES else []
    return ", or ".join(shown + more)


def _inline_spans(prose: str) -> List[str]:
    return [m.group(1) for m in INLINE_MATH_RE.finditer(prose)]


def _has_ignore_file(lines: List[str]) -> bool:
    """True if an `ignore-file` directive stands outside any code fence."""
    fence: Optional[Tuple[str, int]] = None
    for raw in lines:
        m = FENCE_RE.match(raw)
        if fence is not None:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            continue
        if m:
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        d = DIRECTIVE_RE.match(raw)
        if d and d.group(1) == "ignore-file":
            return True
    return False


def _find_env_end(line: str, env: str) -> int:
    """Index of the exact `\\end{env}` (or starred form), else -1."""
    m = re.search(r"\\end\{" + re.escape(env) + r"\*?\}", line)
    return m.start() if m else -1


def _div_is_notation(attrs: str) -> bool:
    return bool(NOTATION_CLASS_RE.search(QUOTED_RE.sub("", attrs)))


def _label_tokens(body: str, in_label: bool) -> List[str]:
    """Log-odds tokens in the text of one string, when it is a label."""
    text = CODE_BRACES_RE.sub("", CODE_ESCAPED_QUOTE_RE.sub(r"\1", body))
    if in_label and LOGODDS_CONTEXT_RE.search(text) and not LOGODDS_EXEMPT_RE.search(text):
        return [m.group(1) + LOGODDS_SUFFIX for m in LOGODDS_LETTER_RE.finditer(text)]
    return []


def _scan_chunk_line(raw: str, state: dict) -> List[str]:
    """Log-odds tokens in the label strings of one line of a code chunk.

    ``state`` carries what earlier lines of the chunk left open: ``calls`` is
    the stack of (call name, enclosing argument) pairs, the name ``""`` for a
    bare parenthesis, so a ``labs(`` that ends its line still covers the
    arguments below it; ``arg`` is the argument being read, so ``label =`` at
    the end of a line still labels the string on the next; and ``open`` is a
    triple-quoted string still unclosed at the end of the line, as (quote, is a
    label), so it is read on every line; an ordinary quote is not carried over.
    A ``label``-like argument counts only in a plot call (``PLOT_CALLS``,
    ``geom_*``, ``scale_*`` or a label call) and ends at the first value that
    is not a string or a call.  A string counts as a label when
    it sits inside a label call or is the value of a label argument.  Comments
    are skipped, and so is ``{...}`` in a string (an f-string field).  A
    comment ``check-literal-math-letters: allow`` sets ``state["allow"]``; the
    same words inside a string do not.
    """
    tokens: List[str] = []
    calls: List[Tuple[str, str]] = state["calls"]
    i, n = 0, len(raw)
    if state.get("open"):
        quote, in_label = state["open"]
        j = 0
        while j < n and not raw.startswith(quote, j):
            j += 2 if raw[j] == "\\" else 1
        tokens.extend(_label_tokens(raw[:j], in_label))
        if j >= n:
            return tokens
        state["open"] = None
        i = j + len(quote)
    while i < n:
        ch = raw[i]
        if ch == "#":
            if CODE_ALLOW_RE.search(raw, i):
                state["allow"] = True
            break
        if ch in "\"'":
            quote = ch * 3 if raw.startswith(ch * 3, i) else ch
            j = i + len(quote)
            while j < n and not raw.startswith(quote, j):
                j += 2 if raw[j] == "\\" else 1
            in_label = state["arg"] in LABEL_ARGS or any(
                c in LABEL_CALLS or c.startswith("scale_") or outer in LABEL_ARGS
                for c, outer in calls)
            tokens.extend(_label_tokens(raw[i + len(quote):j], in_label))
            if j >= n and len(quote) == 3:
                state["open"] = (quote, in_label)
            state["arg"] = ""
            i = j + len(quote)
            continue
        if ch.isalnum() or ch in "_$@":
            # a value that is neither a string nor a call ends the argument
            word = CODE_WORD_RE.match(raw, i)
            i = word.end()
            rest = raw[i:].lstrip()
            if not rest.startswith(("(", '"', "'")):
                state["arg"] = ""
            continue
        if ch == "(":
            m = re.search(r"([A-Za-z_][\w.]*)\s*$", raw[:i])
            calls.append((m.group(1).split(".")[-1] if m else "", state["arg"]))
            state["arg"] = ""
        elif ch == ")":
            state["arg"] = calls.pop()[1] if calls else ""
        elif ch == ",":
            state["arg"] = ""
        elif ch == "=" and raw[i - 1:i] not in ("=", "!", "<", ">") and raw[i + 1:i + 2] != "=":
            m = CODE_ARG_NAME_RE.search(raw[:i])
            inner = calls[-1][0] if calls else None
            plotty = inner is not None and (
                inner in LABEL_CALLS or inner in PLOT_CALLS
                or inner.startswith(("scale_", "geom_")))
            name = m.group(1) if m else ""
            state["arg"] = name if plotty and name in LABEL_ARGS else ""
        i += 1
    return tokens


def scan_file(lines: List[str]) -> Tuple[List[Finding], int]:
    """Findings (one per line) and the number of math spans scanned."""
    if _has_ignore_file(lines):
        return [], 0

    findings: List[Finding] = []
    spans = 0
    fence: Optional[Tuple[str, int]] = None
    in_comment = False
    in_display = False
    env: Optional[str] = None
    divs: List[Div] = []
    allow_through = 0  # last line number covered by an `allow` directive
    bad_example = False  # inside a blockquote paragraph that opens with a cross mark
    good_example = False  # inside a blockquote paragraph that opens with a check mark
    quote_open = True  # the next quote line opens a paragraph
    quote_depth = 0  # nesting depth of the previous quote line
    chunk_state: dict = {"calls": [], "arg": ""}  # left open in the current chunk
    context = symbol_roles.role_context(lines) if ROLES else None
    start = 0

    if lines and lines[0].strip() == "---":
        for k in range(1, len(lines)):
            if lines[k].strip() in ("---", "..."):
                start = k + 1
                break

    for idx in range(start, len(lines)):
        lineno = idx + 1
        raw = lines[idx]
        if fence is not None:
            m = FENCE_RE.match(raw)
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
            else:
                code_tokens = _scan_chunk_line(raw, chunk_state)
                if chunk_state.pop("allow", False):
                    allow_through = lineno + 1  # this line and the next
                if code_tokens and lineno > allow_through:
                    findings.append(Finding(lineno, tuple(code_tokens)))
            continue
        m = FENCE_RE.match(raw)
        if m and not in_display and env is None:
            fence = (m.group(1)[0], len(m.group(1)))
            chunk_state = {"calls": [], "arg": ""}
            continue

        directive = None if in_comment else DIRECTIVE_RE.match(raw)
        if (directive and directive.group(1) == "allow") or (
                not in_comment and QUOTED_ALLOW_RE.match(raw)):
            allow_through = lineno + 1

        line, in_comment = _mask_html_comments(raw, in_comment)
        if not line.strip():
            in_display = False
            env = None  # a blank line ends an unclosed environment, as for $$
            bad_example = good_example = False
            quote_open = True
            quote_depth = 0
            continue

        quote = QUOTE_RE.match(line)
        if quote is None or not quote.group(2).strip():
            # a non-quote line or an empty `>` ends the paragraph
            bad_example = good_example = False
            quote_open = True
            quote_depth = 0
        else:
            text = quote.group(2).lstrip()
            depth = quote.group(1).count(">")
            if depth != quote_depth:  # entering or leaving a nested quote
                bad_example = good_example = False
                quote_open = True
            quote_depth = depth
            # a cross mark starts a counter-example only when it opens the
            # paragraph or follows a check-mark paragraph, not in mid-paragraph
            if text.startswith(BAD_EXAMPLE_MARK) and (quote_open or good_example):
                bad_example, good_example = True, False
            elif text.startswith(GOOD_EXAMPLE_MARK):
                # only a check mark that opens the paragraph (or ends a
                # counter-example) makes a check-mark paragraph
                good_example = quote_open or bad_example or good_example
                bad_example = False
            quote_open = False

        if not in_display and env is None:
            dm = DIV_RE.match(line)
            if dm:
                colons, attrs = len(dm.group(1)), dm.group(2)
                if attrs:
                    divs.append(Div(colons, _div_is_notation(attrs)))
                elif divs:
                    divs.pop()  # Pandoc: any fence line closes the innermost div
                continue

        line = mdmask.mask_code_spans(line).replace("\\$", "  ")
        math: List[str] = []

        if env is not None:
            end = _find_env_end(line, env)
            if end < 0:
                math.append(line)
            else:
                math.append(line[:end])
                env = None
        elif not in_display and ENV_BEGIN_RE.match(line):
            name = ENV_BEGIN_RE.match(line).group(1)
            end = _find_env_end(line, name)
            if end < 0:
                math.append(line)
                env = name
            else:
                math.append(line[:end])
        else:
            pos = 0
            while pos <= len(line):
                if in_display:
                    j = line.find("$$", pos)
                    if j < 0:
                        math.append(line[pos:])
                        break
                    math.append(line[pos:j])
                    pos, in_display = j + 2, False
                else:
                    j = line.find("$$", pos)
                    prose = line[pos:] if j < 0 else line[pos:j]
                    math.extend(_inline_spans(prose))
                    if j < 0:
                        break
                    pos, in_display = j + 2, True

        math = [seg for seg in math if seg.strip()]
        if any(d.notation for d in divs) or lineno <= allow_through or bad_example:
            continue
        tokens: List[str] = []
        for seg in math:
            spans += 1
            tokens.extend(scan_math(seg))
        if LOGODDS_CONTEXT_RE.search(line) and not LOGODDS_EXEMPT_RE.search(line):
            for seg in math:
                for lm in LOGODDS_LETTER_RE.finditer(_blank_text_args(seg)):
                    letter = lm.group(1)
                    if letter in tokens:  # the generic token says it already
                        tokens.remove(letter)
                    tokens.append(letter + LOGODDS_SUFFIX)
        if CLASSRULE_CONTEXT_RE.search(line):
            for seg in math:
                for cm in CLASSRULE_LETTER_RE.finditer(_blank_text_args(seg)):
                    letter = cm.group(1)
                    if letter in tokens:  # the generic token says it already
                        tokens.remove(letter)
                    tokens.append(letter + CLASSRULE_SUFFIX)
        roles = symbol_roles.role_messages(line, math, lineno, context) if context else []
        if tokens or roles:
            findings.append(Finding(lineno, tuple(tokens), tuple(roles)))
    return findings, spans


# -- Messages ----------------------------------------------------------------

def _describe(token: str) -> str:
    if token.startswith("\\") and token[1:] in DEPRECATED:
        return f"{token} is deprecated -> {DEPRECATED[token[1:]]}"
    if token.startswith("\\") and token[1:] in WRAPPERS:
        return (f"{token} is a generic wrapper -> use the semantic macro that "
                f"names this quantity, or add one to Morrison-Lab/macros")
    if token.endswith(LOGODDS_SUFFIX):
        letter = token[0]
        return (f"{letter} -> \\logodds if this is the log-odds "
                f"(the course symbol is eta, not {letter})")
    if token.endswith(CLASSRULE_SUFFIX):
        return ("c -> \\classrule if this is a classification rule, "
                "or \\classrulef{x} for the class it predicts at x")
    if token.endswith(OPERATOR_SUFFIX):
        return f"{token[0]}(...) -> {_candidates(OPERATOR_MACROS[token[0]])}"
    if token in LETTER_MACROS:
        return f"{token} -> {_candidates(LETTER_MACROS[token])}"
    if token.startswith("\\"):
        suggestion = GREEK_SUGGESTIONS.get(token[1:])
    else:
        suggestion = LATIN_SUGGESTIONS.get(token)
    return f"{token} -> {suggestion}" if suggestion else token


def format_message(tokens: Tuple[str, ...]) -> str:
    seen: List[str] = []
    for token in tokens:
        if token not in seen:
            seen.append(token)
    shown = "; ".join(_describe(t) for t in seen[:8])
    more = f"; and {len(seen) - 8} more" if len(seen) > 8 else ""
    return (f"Literal letter(s) or deprecated macro(s) in math: {shown}{more}. "
            f"Fix: {GENERIC_ADVICE}")


# -- Git plumbing ------------------------------------------------------------

compile_ignores = diffscope.compile_ignores


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    spans: int
    skipped: bool


def _kept(token: str) -> bool:
    if token.startswith("\\") and (token[1:] in DEPRECATED or token[1:] in WRAPPERS):
        return True
    if token.endswith((CLASSRULE_SUFFIX, OPERATOR_SUFFIX)):  # rules kept in every mode
        return True
    return token in ONLY_LETTERS


def restrict_to_letters(findings: List[Finding]) -> List[Finding]:
    """Drop the tokens ``ONLY_LETTERS`` does not name; unchanged when it is empty."""
    if not ONLY_LETTERS:
        return findings
    kept: List[Finding] = []
    for finding in findings:
        tokens = tuple(t for t in finding.tokens if _kept(t))
        if tokens or finding.roles:
            kept.append(Finding(finding.line, tokens, finding.roles))
    return kept


def run_check(base_ref: str, globs: List[str], ignores: List["re.Pattern[str]"],
              whole_tree: bool) -> Report:
    """Scan the added lines since ``base_ref``, or every line when whole-tree."""
    wanted: Dict[str, Optional[Set[int]]] = {}
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return Report([], 0, 0, 0, True)
        for rel in paths:
            if not diffscope.ignored(rel, ignores):
                wanted[rel] = None
    else:
        if not base_ref:
            return Report([], 0, 0, 0, True)
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if base is None or not base.strip():
            return Report([], 0, 0, 0, True)
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return Report([], 0, 0, 0, True)
        added, deleted = diffscope.parse_diff(diff)
        for rel, numbered in added.items():
            if diffscope.ignored(rel, ignores):
                continue
            wanted[rel] = {n for n, text in numbered.items()
                           if not (text.strip() and text in deleted)}

    findings: List[Tuple[str, Finding]] = []
    files = lines = spans = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        file_findings, file_spans = scan_file(content)
        spans += file_spans
        for finding in restrict_to_letters(file_findings):
            if keep is None or finding.line in keep:
                findings.append((rel, finding))
    return Report(findings, files, lines, spans, False)


def main() -> int:
    base_ref = os.environ.get("LML_BASE_REF", "").strip()
    globs = os.environ.get("LML_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = compile_ignores(
        diffscope.split_list(os.environ.get("LML_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("LML_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("LML_WHOLE_TREE", False)

    global KNOWN_ONLY, ROLES
    ROLES = diffscope.env_flag("LML_ROLES", False)
    mode = os.environ.get("LML_MODE", "all").strip().lower() or "all"
    if mode not in ("all", "known"):
        print(f"::error::LML_MODE must be 'all' or 'known', not '{mode}'.")
        return 2
    KNOWN_ONLY = mode == "known"
    for path in os.environ.get("LML_DEPRECATED_FILES", DEFAULT_DEPRECATED_FILE).split():
        DEPRECATED.update(load_deprecated(path))
    WRAPPERS.clear()
    WRAPPERS.update(w.lstrip("\\") for w in os.environ.get("LML_WRAPPERS", "").split())
    ONLY_LETTERS.clear()
    ONLY_LETTERS.update(os.environ.get("LML_LETTERS", "").split())
    if ONLY_LETTERS:
        # The named letters are flagged whether or not they have a macro.
        KNOWN_ONLY = False

    for table in (LETTER_MACROS, OPERATOR_MACROS, MEANINGS):
        table.clear()
    macros_file = os.environ.get("LML_MACROS_FILE", "").strip()
    if macros_file:
        load_macros(macros_file)
    OPERATORS.clear()
    operators = os.environ.get("LML_OPERATORS", "").split()
    if operators and not macros_file:
        print("::warning::The operators input needs macros-file, which names the macros "
              "to suggest, so no operator is checked.")
        operators = []
    for letter in operators:
        if letter in OPERATOR_MACROS:
            OPERATORS.add(letter)
        else:
            print(f"::warning::No macro in the macros file '{macros_file}' prints the "
                  f"operator {letter}, so its uses are not checked.")

    report = run_check(base_ref, globs, ignores, whole_tree)

    if report.skipped:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        # With no base-ref (a push run) the skip is expected, so it is not an annotation.
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the literal-math-letters check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every literal letter the corpus already carries)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(
        f"Examined {report.lines} line(s) across {report.files} file(s), "
        f"{report.spans} math span(s) (scope: {scope})."
    )
    if not report.findings:
        print("No literal letters in math.")
        return 0

    severity = "error" if fail else "warning"
    letters = 0
    for rel, finding in report.findings:
        where = f"file={diffscope.escape_property(rel)},line={finding.line}"
        if finding.tokens:
            letters += 1
            print(f"::{severity} {where}::{format_message(finding.tokens)}")
        for message in finding.roles:
            print(f"::warning {where}::{message}")
    print(f"\n{letters} line(s) carry literal letters in math.")
    return 1 if fail and letters else 0


if __name__ == "__main__":
    sys.exit(main())
