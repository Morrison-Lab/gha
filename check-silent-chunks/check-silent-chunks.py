#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a code chunk that readers can see but that shows no result.

The lab's rule (Morrison-Lab/ai-config's
``shared/writing/quarto-visible-chunk-results.md``, ai-config#4280) is that
every visible code chunk in a rendered document produces a figure, a table,
or console output.  A chunk that only assigns shows code with nothing that
says what the code made.

What this rule reads: executable ``{r}`` and ``{python}`` chunks of ``.qmd`` and
``.Rmd`` files.  A chunk is flagged when it holds code and every top-level
statement is known to print nothing:

- R: an assignment, a ``for``, ``while``, or ``repeat`` loop, or a call that
  returns invisibly (``library()``, ``set.seed()``, ``options()``, and the
  rest of ``R_SILENT_CALLS``);
- Python: an assignment, an import, a definition, or a call that shows
  nothing (``np.random.seed()``, ``items.append()``, and the rest of
  ``PY_SILENT_CALLS`` and ``PY_SILENT_METHODS``).

A statement the check cannot place counts as showing a result, so a chunk
that ends in an unfamiliar call is never flagged.

What is not flagged:

- a chunk that readers never see or that never runs: ``include``, ``echo``, or ``eval`` is false in
  the chunk's options or in the page's front matter.  An option set by an
  expression counts as false, since the check cannot evaluate it;
- a chunk with no code of its own (``file:``, ``ref.label``);
- a Python chunk that does not parse, such as one with a notebook magic;
- a chunk with ``<!-- check-silent-chunks: allow: <reason> -->`` on the last
  non-blank line before its fence.  The reason is required.

A second rule, off unless ``CSL_ADJACENT_CHUNKS`` is true, flags two shown
chunks with nothing between them that belong in one chunk or one language
tabset (gha#1253).  It reads ``{julia}`` chunks too.  ``adjacent_chunks.py``
holds it.

Design notes, in the model of ``check-figure-keys``:

- **Diff-scoped by default.** A chunk is reported when a PR adds any of its
  lines.  An added line whose exact text was also deleted in the same diff is
  treated as moved.  A pair is reported when the changed files hold it more
  often than they did at the base, so deleting the text between two chunks
  counts too.  ``CSL_WHOLE_TREE=true`` scans everything.
- **Skip, not fall back.** With no base ref, or when the diff cannot be
  computed, the check skips instead of scanning the whole tree.
- **Warn-only by default** (``CSL_FAIL`` defaults to false).

Configuration (environment variables, set by the composite action):
  CSL_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                   skip the check.
  CSL_GLOBS        Space-separated git pathspecs.
  CSL_PATHS_IGNORE Comma/newline-separated glob patterns to skip (``*``,
                   ``?`` and recursive ``**``).
  CSL_FAIL         "true" => exit 1 on a finding.
  CSL_WHOLE_TREE   "true" => scan every tracked matching file in full.
  CSL_ADJACENT_CHUNKS  "true" => also flag neighboring chunks that belong
                   together; default "false".
"""

import ast
import importlib.util
import os
import re
import sys
import textwrap
import warnings
from typing import Container, Dict, Hashable, List, NamedTuple, Optional, Set, Tuple

_HERE = os.path.dirname(os.path.realpath(__file__))
_ROOT = os.path.join(_HERE, os.pardir)
sys.path.insert(0, os.path.join(_ROOT, "check-common"))
import diffscope  # noqa: E402
import mdmask  # noqa: E402

sys.path.insert(0, _HERE)
from adjacent_chunks import (  # noqa: E402
    LANGUAGE_NAMES, Chunk, Pair, find_pairs, format_pair, pair_key)

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _load_r_splitter():
    """check-r-head's module, whose R statement splitter this check reuses."""
    path = os.path.join(_ROOT, "check-r-head", "check-r-head.py")
    spec = importlib.util.spec_from_file_location("check_r_head", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rhead = _load_r_splitter()

DEFAULT_GLOBS = "*.qmd *.Rmd"
_DEFAULT_FAIL = False

# An executable chunk's info string, such as ``{r}`` or ``{python, echo=F}``.
# Only the neighboring-chunks rule reads Julia chunks.
CHUNK_RE = re.compile(r"^\s*(?:`{3,}|~{3,})\s*\{\s*(r|R|python|julia)(?![\w.])([^}]*)\}")
DIV_RE = re.compile(r"^\s*:{3,}(.*)$")
TABSET_RE = re.compile(r"(?:^|[\s{])\.?panel-tabset\b")
OPTION_LINE_RE = re.compile(r"^\s*#\|\s?(.*)$")
ALLOW_RE = re.compile(r"<!--\s*check-silent-chunks:\s*allow:\s*(\S[^>]*?)\s*-->")

# The options that hide a chunk's source, or keep it from running.
HIDING_OPTIONS = ("include", "echo", "eval")
# Values that leave the source shown and run.  Anything else (false, or an
# expression this check cannot evaluate) counts as hidden.
SHOWN_RE = re.compile(r"^(?:true|t|yes|fenced|\[.*|-?\d.*|c\(.*)$", re.IGNORECASE)

# R functions whose value does not print at top level.  Setters that return
# the old value invisibly count only when they are given an argument.
R_SILENT_CALLS = frozenset("""
    library require requireNamespace suppressPackageStartupMessages invisible
    set.seed assign rm source attach detach setwd data theme_set theme_update
    theme_replace registerDoParallel plan setattr setDT setDTthreads
    saveRDS save load dir.create write.csv write.table
    write_csv write_tsv write_rds ggsave setClass setGeneric setMethod
    setValidity py_require use_python use_virtualenv use_condaenv
    conflicts_prefer conflict_prefer registerS3method local_options
    local_seed Sys.setenv Sys.unsetenv on.exit
""".split())
R_SILENT_SETTERS = frozenset(["options", "par", "RNGkind"])
# These pass their first argument's visibility through.
R_WRAPPERS = frozenset(["suppressWarnings", "suppressMessages"])
R_KNIT_SET_RE = re.compile(
    r"^\s*(?:knitr::)?(?:opts_chunk|opts_knit|knit_hooks|knit_engines)\$set\s*\(")
R_LOOP_RE = re.compile(r"^\s*(?:for|while|repeat)\b")
R_FUNCTION_RE = re.compile(r"^\s*(?:function\s*\(|\\\s*\()")
# Calls that put something on the page wherever they sit in a statement.
R_OUTPUT_RE = re.compile(
    r"\b(?:print|cat|message|warning|str|writeLines|plot|hist|barplot|boxplot|"
    r"curve|pairs|image|contour|persp|matplot|pie|mosaicplot|coplot|"
    r"stripchart|dotchart|walk|pwalk|walk2|iwalk)\s*\(")

# Python calls that show nothing, by dotted name or by method name.
PY_SILENT_CALLS = frozenset("""
    random.seed np.random.seed numpy.random.seed torch.manual_seed
    torch.set_default_dtype torch.set_num_threads torch.set_printoptions
    np.set_printoptions numpy.set_printoptions pd.set_option pandas.set_option
    warnings.filterwarnings warnings.simplefilter plt.style.use plt.rc
    matplotlib.use sns.set sns.set_theme sns.set_style sns.set_palette
    sys.path.append sys.path.insert os.chdir os.makedirs logging.basicConfig
    set_config sklearn.set_config setattr
""".split())
PY_SILENT_METHODS = frozenset(
    "append extend insert add update sort reverse clear".split())
# Names whose use means the statement may print or draw.
PY_OUTPUT_NAMES = frozenset(
    "print display plt sns ax axs axes fig pprint".split())
PY_OUTPUT_METHODS = frozenset("plot hist boxplot show scatter bar".split())
_PY_NEVER_SHOWN = (ast.Import, ast.ImportFrom, ast.FunctionDef,
                   ast.AsyncFunctionDef, ast.ClassDef, ast.Pass, ast.Delete,
                   ast.Assert, ast.Global, ast.Nonlocal)
_PY_ASSIGNMENTS = (ast.Assign, ast.AnnAssign, ast.AugAssign)
_PY_COMPOUND = (ast.For, ast.While, ast.If, ast.With, ast.Try)


class Finding(NamedTuple):
    start: int
    end: int
    message: str
    pair: Optional[Pair] = None  # set for the neighboring-chunks rule


# -- R ----------------------------------------------------------------------

def r_statement_is_silent(code: str) -> bool:
    """Whether a top-level R statement is known to print nothing."""
    if R_LOOP_RE.match(code):
        return not R_OUTPUT_RE.search(code)
    # A formula's or a condition's ``=`` never sits at depth 0, so an
    # assignment operator there is an assignment.
    parts = rhead.split_top(code, rhead.ASSIGN_RE)
    if len(parts) > 1:
        defines = any(R_FUNCTION_RE.match(part) for part in parts)
        return defines or not R_OUTPUT_RE.search(code)
    if R_KNIT_SET_RE.match(code):
        return True
    stages = rhead.split_top(code, rhead.PIPE_RE)
    call = rhead.call_parts(stages[-1])
    if call is None:
        return False
    name = call[0].rsplit(":", 1)[-1]
    arguments = call[1].strip()
    if name in R_WRAPPERS and len(stages) == 1 and arguments:
        inner = rhead.first_argument(arguments).strip()
        if inner.startswith("{") and inner.endswith("}"):
            # Braces hold statements whose newlines the splitter has joined.
            return False
        return r_statement_is_silent(inner)
    if name in R_SILENT_SETTERS:
        return bool(arguments)
    return name in R_SILENT_CALLS and (bool(arguments) or len(stages) > 1)


def r_chunk_is_silent(body: List[Tuple[int, str]]) -> bool:
    """Whether an R chunk holds code and none of it prints."""
    code = [s.code for s in rhead.statements(body) if s.code.strip()]
    return bool(code) and all(r_statement_is_silent(c) for c in code)


# -- Python -----------------------------------------------------------------

def dotted_name(node: ast.AST) -> str:
    """``np.random.seed`` for the matching attribute chain, else ``""``."""
    names: List[str] = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return ""
    return ".".join([node.id, *reversed(names)])


def py_call_is_silent(node: ast.AST) -> bool:
    """Whether an expression statement is a call known to show nothing."""
    if not isinstance(node, ast.Call):
        return False
    if dotted_name(node.func) in PY_SILENT_CALLS:
        return True
    return (isinstance(node.func, ast.Attribute)
            and node.func.attr in PY_SILENT_METHODS)


def py_may_output(node: ast.AST) -> bool:
    """Whether a call inside ``node`` may print or draw."""
    for call in ast.walk(node):
        if not isinstance(call, ast.Call) or py_call_is_silent(call):
            continue
        if isinstance(call.func, ast.Attribute) and call.func.attr in PY_OUTPUT_METHODS:
            return True
        if dotted_name(call.func).split(".")[0] in PY_OUTPUT_NAMES:
            return True
    return False


def py_statement_is_silent(stmt: ast.stmt) -> bool:
    """Whether a Python statement is known to show nothing."""
    if isinstance(stmt, _PY_NEVER_SHOWN):
        return True
    if isinstance(stmt, _PY_ASSIGNMENTS):
        return not py_may_output(stmt)
    if isinstance(stmt, _PY_COMPOUND):
        calls = [n.value for n in ast.walk(stmt) if isinstance(n, ast.Expr)]
        return (all(py_call_is_silent(c) for c in calls)
                and not py_may_output(stmt))
    return isinstance(stmt, ast.Expr) and py_call_is_silent(stmt.value)


def py_chunk_is_silent(body: List[Tuple[int, str]]) -> bool:
    """Whether a Python chunk parses, holds code, and shows none of it."""
    source = textwrap.dedent("\n".join(text for _, text in body))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return False
    return bool(tree.body) and all(py_statement_is_silent(s) for s in tree.body)


# -- Chunk options ----------------------------------------------------------

def _hides(value: str) -> bool:
    """Whether an option's value hides the chunk, or cannot be evaluated."""
    return not SHOWN_RE.match(value.strip().strip("\"'"))


def header_options(header: str) -> Dict[str, str]:
    """Options in a chunk header, such as ``{r label, echo=FALSE}``."""
    pairs = re.findall(r"([\w.-]+)\s*=\s*([^,]*(?:\([^)]*\))?[^,]*)", header)
    options = {name.lower(): value.strip() for name, value in pairs}
    # A label can stand bare in front, as in ``{r setup}`` or ``{r "load data"}``.
    label = header.strip().lstrip(",").split(",")[0].strip()
    return {"label": label, **options} if label and "=" not in label else options


def body_options(body: List[Tuple[int, str]]) -> Dict[str, str]:
    """Options in the ``#|`` lines that open a chunk."""
    found: Dict[str, str] = {}
    for _, text in body:
        m = OPTION_LINE_RE.match(text)
        if not m:
            break
        option = re.match(r"([\w.-]+)\s*:\s*(.*?)(?:\s+#.*)?$", m.group(1))
        if option:
            found[option.group(1).lower()] = option.group(2).strip()
    return found


def front_matter_options(lines: List[str]) -> Dict[str, str]:
    """Hiding options in the page's front matter, top level or ``execute:``."""
    found: Dict[str, str] = {}
    if not lines or lines[0].rstrip() != "---":
        return found
    parent = ""
    for text in lines[1:]:
        if text.rstrip() in ("---", "..."):
            break
        m = re.match(r"(\s*)([\w-]+):\s*(.*?)(?:\s+#.*)?$", text)
        if not m:
            continue
        if not m.group(1):
            parent = m.group(2)
        nested = bool(m.group(1)) and parent == "execute"
        if m.group(2) in HIDING_OPTIONS and m.group(3) and (nested or not m.group(1)):
            found[m.group(2)] = m.group(3)
    return found


# -- Scanning ---------------------------------------------------------------

def is_shown(options: Dict[str, str]) -> bool:
    """Whether readers see a chunk with these options, and it runs."""
    return not any(_hides(options[name]) for name in HIDING_OPTIONS if name in options)


def is_silent(chunk: Chunk) -> bool:
    """Whether the chunk holds code that is known to show no result."""
    if chunk.language == "julia":
        return False
    silent = py_chunk_is_silent if chunk.language == "python" else r_chunk_is_silent
    return silent(chunk.body)


def read_chunks(lines: List[str]) -> List[Chunk]:
    """Every executable chunk of a page, in order."""
    page_options = front_matter_options(lines)
    found: List[Chunk] = []
    fence: Optional[Tuple[str, int]] = None
    opened: Optional["re.Match[str]"] = None
    start = 0
    body: List[Tuple[int, str]] = []
    divs: List[bool] = []  # per open div, whether it is a .panel-tabset
    in_comment = False
    previous = ""  # the last non-blank line outside a fence
    adjacent = False  # nothing that readers see since the last chunk
    for number, raw in enumerate(lines, 1):
        m = mdmask.FENCE_RE.match(raw)
        if fence is None:
            if m and not in_comment:
                fence = (m.group(1)[0], len(m.group(1)))
                opened, start, body = CHUNK_RE.match(raw), number, []
                continue
            # Readers see a code span, so it is masked with a visible fill.
            masked, in_comment = mdmask.mask_markdown_line(raw, in_comment, "x")
            previous = raw if raw.strip() else previous
            adjacent = adjacent and not masked.strip()
            div = DIV_RE.match(masked)
            if div and div.group(1).strip():
                divs.append(bool(TABSET_RE.search(div.group(1))))
            elif div and divs:
                divs.pop()
            continue
        if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] \
                and not m.group(2):
            if opened:
                options = {**header_options(opened.group(2)), **body_options(body)}
                found.append(Chunk(
                    start, number, opened.group(1).lower(), options, body,
                    is_shown({**page_options, **options}), any(divs), adjacent,
                    bool(ALLOW_RE.search(previous))))
            adjacent = opened is not None
            fence, opened, previous = None, None, ""
            continue
        body.append((number, raw))
    return found


def scan_file(lines: List[str], adjacent: bool = False) -> List[Finding]:
    """Every shown chunk of a page that shows no result, and with ``adjacent``
    every pair of neighboring chunks that belongs in one chunk or one tabset."""
    chunks = read_chunks(lines)
    found = [Finding(c.start, c.end, format_silent(c)) for c in chunks
             if c.shown and not c.allowed and is_silent(c)]
    if adjacent:
        found += [Finding(p.second.start, p.second.end, format_pair(p), p)
                  for p in find_pairs(chunks)]
    return found


def format_silent(chunk: Chunk) -> str:
    return (f"This {LANGUAGE_NAMES[chunk.language]} chunk is shown "
            "to readers but produces no figure, table, or output. End it with "
            "an expression that shows what it made, merge it into the chunk "
            "that displays the result, or hide it with `#| include: false`.")


class Report(NamedTuple):
    findings: List[Tuple[str, Finding]]
    files: int
    lines: int
    skipped: bool


def is_new(finding: Finding, added: Set[int], carried: Container[Hashable]) -> bool:
    """Whether the diff made a finding, by its added lines or, for a pair,
    by what the changed files held before."""
    if finding.pair:
        return pair_key(finding.pair) not in carried
    return any(finding.start <= n <= finding.end for n in added)


def run_check(base_ref: str, globs: List[str], ignores: list,
              whole_tree: bool, adjacent: bool = False) -> Report:
    """Scan the added lines since ``base_ref``, or every line when whole-tree."""
    wanted: Dict[str, Optional[Set[int]]] = {}
    carried: Container[Hashable] = ()
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return Report([], 0, 0, True)
        for rel in paths:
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
        carried = diffscope.CarriedOver(
            base.strip(), globs, ignores,
            lambda _path, page: [pair_key(p) for p in find_pairs(read_chunks(page))])

    findings: List[Tuple[str, Finding]] = []
    files = lines = 0
    for rel in sorted(wanted):
        content = diffscope.read_lines(rel)
        if content is None:
            continue
        files += 1
        keep = wanted[rel]
        lines += len(content) if keep is None else len(keep)
        for f in scan_file(content, adjacent):
            if keep is None or is_new(f, keep, carried):
                findings.append((rel, f))
    return Report(findings, files, lines, False)


def main() -> int:
    base_ref = os.environ.get("CSL_BASE_REF", "").strip()
    globs = os.environ.get("CSL_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CSL_PATHS_IGNORE", "")))
    fail = diffscope.env_flag("CSL_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CSL_WHOLE_TREE", False)
    adjacent = diffscope.env_flag("CSL_ADJACENT_CHUNKS", False)

    report = run_check(base_ref, globs, ignores, whole_tree, adjacent)

    if report.skipped:
        if whole_tree:
            reason = "could not list the tracked files"
        elif base_ref:
            reason = f"could not diff against '{base_ref}'"
        else:
            reason = "no base-ref given"
        level = "::warning::" if base_ref else ""
        print(
            f"{level}Skipping the silent chunk check for this run "
            f"({reason}; not falling back to a whole-tree scan, which would "
            f"reflag every silent chunk the repository already has)."
        )
        return 0

    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Examined {report.lines} line(s) across {report.files} file(s) "
          f"(scope: {scope}).")
    severity = "error" if fail else "warning"
    for rel, f in report.findings:
        print(f"::{severity} file={diffscope.escape_property(rel)},"
              f"line={f.start}::{f.message}")
    if not report.findings:
        print("Every examined code chunk that readers see passes.")
        return 0
    print(f"\n{len(report.findings)} finding(s).")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
