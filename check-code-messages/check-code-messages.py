#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Keep warnings and non-output messages out of rendered code.

The lab's rule (Ezra, 2026-10-26): code in the notes shows its output and
nothing else, so a render prints no warning and no message. The commonest
case is the message ggplot2 prints when ``geom_smooth()`` is not told its
``method`` and ``formula``. Two checks, one per way the rule is broken:

**Source lint** (``CCM_GLOBS``). Flags a call that is known to print a
message unless it is given an argument:

- ``geom_smooth()`` or ``stat_smooth()`` without both a ``method`` and a
  ``formula`` argument (ggplot2 prints a message for either default);
- ``geom_histogram()`` or ``stat_bin()`` with none of ``bins``, ``binwidth``
  and ``breaks`` (the "using bins = 30" message).

It also flags a statement at the top level of a ``{python}`` chunk that binds
``_``, such as ``for _ in range(3):`` or ``_ = ax.plot(x)`` (gha#3090).
reticulate reads ``_``, where Python keeps the value of the last expression,
and hides that value when it is a matplotlib object. A global ``_`` takes its
place for the rest of the page, so every later matplotlib call prints its
return value, such as ``Text(0.5, 0, 'x')``. Reproduced 2026-12-27 with
reticulate and knitr. A ``_`` in a function, class or comprehension is local.

In a ``.qmd``, ``.Rmd`` or ``.md`` file only the lines of R code chunks and
``{python}`` chunks are read, so prose and inline code that name these
functions are not flagged; a ``.R`` file is read in full.

The call is read across lines up to its closing parenthesis, outside strings
and comments. Diff-scoped by default: only a call that spans a line added
since ``CCM_BASE_REF`` is reported, so a corpus's existing calls are not
reflagged. A call that the diff moves together with the code around it, up to
the nearest blank line or chunk fence, is not reflagged either.
``CCM_WHOLE_TREE=true`` scans every tracked file in full.

**Rendered output** (``CCM_SITE_DIR``). Scans the HTML of a rendered site for
Quarto's ``cell-output-stderr`` blocks, where knitr, reticulate and Jupyter put
every warning and message, and for the text of a few messages that arrive on
standard output. This is what catches the message no source rule predicted.
It always scans the whole site.

Configuration (environment variables, set by the composite action):
  CCM_BASE_REF     Git ref/SHA to diff against. Empty and not whole-tree =>
                   the source lint skips with a warning.
  CCM_GLOBS        Space-separated git pathspecs for the source lint
                   (default: '*.qmd *.Rmd *.R').
  CCM_PATHS_IGNORE  Comma/newline-separated glob patterns of files to
                    skip, matched against the repo-relative path.
  CCM_WHOLE_TREE   "true" => lint every tracked matching file in full.
  CCM_SITE_DIR     Directory of rendered HTML to scan. Empty => skip.
  CCM_SITE_IGNORE  Comma/newline-separated glob patterns, relative to the
                   site directory, to skip.
  CCM_FAIL         "true" => exit 1 on a finding; default "true" (set "false" for warning
                   annotations only).
"""

import ast
import fnmatch
import os
import re
import sys
import textwrap
from typing import Container, Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "check-common"))
import diffscope  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

DEFAULT_GLOBS = "*.qmd *.Rmd *.R"


class Rule(NamedTuple):
    functions: Tuple[str, ...]
    required: Tuple[str, ...]  # arguments the call must name
    all_of: bool  # True: every argument is needed; False: any one will do
    message: str


RULES = (
    Rule(("geom_smooth", "stat_smooth"), ("method", "formula"), True,
         "`{fn}()` needs both `method` and `formula` named, or ggplot2 "
         "prints \"`geom_smooth()` using formula = 'y ~ x'\" (or the "
         "method); add `method = \"lm\", formula = y ~ x` or what you mean"),
    Rule(("geom_histogram", "stat_bin"), ("bins", "binwidth", "breaks"), False,
         "`{fn}()` with no `bins`, `binwidth` or `breaks` prints "
         "\"`stat_bin()` using `bins = 30`\"; choose and name the bins"),
)

CALL_RE = re.compile(
    r"(?<![\w.])(?:ggplot2::)?(" +
    "|".join(f for r in RULES for f in r.functions) + r")\s*\(")


def call_spans(text: str) -> List[Tuple[int, int, str, str]]:
    """(first line, last line, function, argument text) of each rule call.

    Lines are 1-based. The argument text runs to the matching parenthesis,
    skipping parentheses in strings and ``#`` comments.
    """
    out = []
    starts = [0]
    for m in re.finditer("\n", text):
        starts.append(m.end())

    def line_of(pos: int) -> int:
        lo, hi = 0, len(starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if starts[mid] <= pos:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    for m in CALL_RE.finditer(text):
        depth, i, quote = 1, m.end(), ""
        while i < len(text) and depth:
            c = text[i]
            if quote:
                if c == "\\":
                    i += 1
                elif c == quote:
                    quote = ""
            elif c in "\"'`":
                quote = c
            elif c == "#":
                nl = text.find("\n", i)
                i = len(text) if nl < 0 else nl
                continue
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            i += 1
        if depth == 0:
            out.append((line_of(m.start()), line_of(i - 1), m.group(1),
                        text[m.end():i - 1]))
    return out


FENCE_OPEN_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})\s*\{?\s*\.?(\w*)")


def code_only(text: str, langs: Tuple[str, ...] = ("r", "rscript")) -> str:
    """Blank every line outside a chunk of ``langs``, keeping the line numbers.

    Prose and inline code that merely name ``geom_smooth()`` are not calls.
    ``{python}`` as a language means an executed chunk, not a plain fence.
    """
    out, fence, is_r = [], "", False
    for line in text.split("\n"):
        m = FENCE_OPEN_RE.match(line)
        if fence:
            if m and line.strip().startswith(fence) and not m.group(2):
                fence = ""
                out.append("")
            else:
                out.append(line if is_r else "")
        elif m:
            name = m.group(2).lower()
            fence = m.group(1)
            is_r = name in langs or ("{%s}" % name in langs and "{" + name in line.lower())
            out.append("")
        else:
            out.append("")
    return "\n".join(out)


# A chunk option that stops the chunk from running.
NOT_RUN_RE = re.compile(r"^\s*#\|\s*eval\s*:\s*false\b", re.IGNORECASE | re.MULTILINE)
UNDERSCORE_MESSAGE = (
    "`_` bound at the top level of a Python chunk makes every later matplotlib call "
    "on the page print its return value, such as `Text(0.5, 0, 'x')`; name the loop "
    "variable, or end the call with `;` in place of `_ = ...`")
LOCAL_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
                ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def underscore_bindings(code: str) -> List[Tuple[int, int]]:
    """The (first, last) line of each top-level statement in ``code`` that binds ``_``.

    Code that does not parse, such as a chunk with a ``%`` magic, has none.
    """
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    found, queue = [], list(tree.body)
    while queue:
        node = queue.pop()
        if isinstance(node, LOCAL_SCOPES):
            continue
        if isinstance(node, ast.Name) and node.id == "_" and isinstance(node.ctx, ast.Store):
            found.append((node.lineno, node.end_lineno or node.lineno))
        queue.extend(ast.iter_child_nodes(node))
    return sorted(set(found))


def python_faults(text: str) -> Iterator[Tuple[int, int, str]]:
    """The first line, last line, and message of each ``_`` a page's Python chunks bind."""
    lines = code_only(text, ("{python}",)).split("\n")
    fenced = text.split("\n")
    start = None
    for n in range(1, len(lines) + 2):
        # A chunk's lines run from after its opening fence to its closing one.
        inside = n <= len(lines) and (lines[n - 1] or (start is not None and not fenced[n - 1].strip()))
        if inside and start is None:
            start = n
        elif not inside and start is not None:
            code = "\n".join(lines[start - 1:n - 1])
            if not NOT_RUN_RE.search(code):
                for first, last in underscore_bindings(textwrap.dedent(code)):
                    yield start + first - 1, start + last - 1, UNDERSCORE_MESSAGE
            start = None


def code_run(lines: List[str], first: int, last: int) -> str:
    """The text of lines ``first`` to ``last`` and the non-blank lines around them.

    ``geom_smooth() +`` reads the same in every plot, so the lines around a
    call tell which plot it belongs to.
    """
    while first > 1 and lines[first - 2].strip():
        first -= 1
    while last < len(lines) and lines[last].strip():
        last += 1
    return diffscope.block_text(lines[first - 1:last])


def faults(text: str) -> Iterator[Tuple[int, int, str]]:
    """The first line, last line, and message of each finding."""
    for first, last, fn, args in call_spans(text):
        bare = strip_literals(args)
        for rule in RULES:
            if fn not in rule.functions:
                continue
            named = [re.search(rf"(?<![\w.]){a}\s*=(?!=)", bare) is not None
                     for a in rule.required]
            if not (all(named) if rule.all_of else any(named)):
                yield first, last, rule.message.format(fn=fn)


def page_faults(path: str, text: str) -> Tuple[List[str], List[Tuple[int, int, str]]]:
    """The code lines of a file, and its findings in line order."""
    if path.endswith(".R"):
        return text.split("\n"), list(faults(text))
    lines = code_only(text, ("r", "rscript", "{python}")).split("\n")
    return lines, sorted([*faults(code_only(text)), *python_faults(text)])


def lint_text(text: str, added: Optional[Set[int]] = None,
              carried: Container[Tuple[str, str]] = (), path: str = "code.R") -> List[Tuple[int, str]]:
    """Findings (line, message); only calls touching ``added`` if given.

    A call in ``carried``, with the code around it, moved here as it was.
    """
    lines, found = page_faults(path, text)
    return [(first, msg) for first, last, msg in found
            if added is None
            or (any(first <= n <= last for n in added)
                and (code_run(lines, first, last), msg) not in carried)]


def strip_literals(args: str) -> str:
    """Drop ``#`` comments and the contents of strings, so a commented-out
    or quoted ``formula = ...`` does not count as an argument."""
    out, i, quote = [], 0, ""
    while i < len(args):
        c = args[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
                out.append(c)
        elif c in "\"'`":
            quote = c
            out.append(c)
        elif c == "#":
            nl = args.find("\n", i)
            i = len(args) if nl < 0 else nl
            continue
        else:
            out.append(c)
        i += 1
    return "".join(out)


# -- Rendered output -----------------------------------------------------------

STDERR_RE = re.compile(r'class="[^"]*\bcell-output-stderr\b[^"]*"')
TEXT_RES = (
    re.compile(r"`geom_smooth\(\)` using (?:formula|method)"),
    re.compile(r"`stat_bin\(\)` using `bins = 30`"),
)
TAG_RE = re.compile(r"<[^>]+>")


def scan_html(html: str) -> List[Tuple[int, str]]:
    findings = []
    lines = html.split("\n")
    last_block = -10
    for n, line in enumerate(lines, 1):
        if STDERR_RE.search(line):
            # The block's text follows its opening tag, here or on the next line.
            snippet = TAG_RE.sub("", " ".join(lines[n - 1:n + 3])).strip()
            findings.append((n, "warning or message block in rendered "
                             f"output: {snippet[:100]}"))
            last_block = n
            continue
        if n - last_block <= 3:
            continue  # the text of a block already reported
        plain = TAG_RE.sub("", line)
        for rx in TEXT_RES:
            if rx.search(plain):
                findings.append((n, f"message text in rendered output: "
                                 f"{plain.strip()[:100]}"))
                break
    return findings


# -- Git plumbing ----------------------------------------------------------------

def added_lines(diff: str) -> Dict[str, Set[int]]:
    """The added line numbers of each file in a ``-U0`` diff."""
    added, _deleted = diffscope.parse_diff(diff)
    return {path: set(numbered) for path, numbered in added.items()}


def keys(path: str, lines: List[str]) -> List[Tuple[str, str]]:
    """Each finding of a file by its code and message, for ``CarriedOver``."""
    lines, found = page_faults(path, "\n".join(lines))
    return [(code_run(lines, first, last), msg) for first, last, msg in found]


def _read(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as h:
            return h.read()
    except OSError:
        return None


def source_findings(base_ref: str, globs: List[str], whole_tree: bool
                    ) -> Optional[Tuple[List[Tuple[str, int, str]], int]]:
    """Findings and files read, or None when the diff cannot be computed."""
    wanted: Dict[str, Optional[Set[int]]] = {}
    carried: Container[Tuple[str, str]] = ()
    if whole_tree:
        paths = diffscope.git_paths(["ls-files", "--", *globs])
        if paths is None:
            return None
        wanted = {p: None for p in paths}
    else:
        if not base_ref:
            return None
        base = diffscope.run_git(["merge-base", base_ref, "HEAD"])
        if not base or not base.strip():
            return None
        diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                                  base.strip(), "--", *globs])
        if diff is None:
            return None
        wanted = dict(added_lines(diff))
        ignores = diffscope.compile_ignores(
            diffscope.split_list(os.environ.get("CCM_PATHS_IGNORE", "")))
        carried = diffscope.CarriedOver(base.strip(), globs, ignores, keys)
    wanted = diffscope.drop_ignored(wanted, "CCM_PATHS_IGNORE")
    findings, files = [], 0
    for rel in sorted(wanted):
        text = _read(rel)
        if text is None:
            continue
        files += 1
        findings += [(rel, n, msg) for n, msg in lint_text(text, wanted[rel], carried, rel)]
    return findings, files


def site_findings(site_dir: str, ignores: List[str]
                  ) -> Tuple[List[Tuple[str, int, str]], int]:
    findings, files = [], 0
    for root, _dirs, names in os.walk(site_dir):
        for name in sorted(names):
            if not name.endswith(".html"):
                continue
            rel = os.path.relpath(os.path.join(root, name), site_dir)
            rel = rel.replace(os.sep, "/")
            if any(fnmatch.fnmatch(rel, p) for p in ignores):
                continue
            html = _read(os.path.join(root, name))
            if html is None:
                continue
            files += 1
            findings += [(rel, n, msg) for n, msg in scan_html(html)]
    return findings, files


def main() -> int:
    base_ref = os.environ.get("CCM_BASE_REF", "").strip()
    globs = os.environ.get("CCM_GLOBS", DEFAULT_GLOBS).split() or DEFAULT_GLOBS.split()
    whole_tree = diffscope.env_flag("CCM_WHOLE_TREE", False)
    site_dir = os.environ.get("CCM_SITE_DIR", "").strip()
    ignores = [p.strip() for p in re.split(r"[,\n]", os.environ.get("CCM_SITE_IGNORE", "")) if p.strip()]
    fail = diffscope.env_flag("CCM_FAIL", True)
    level = "error" if fail else "warning"
    total = 0

    src = source_findings(base_ref, globs, whole_tree)
    if src is None:
        why = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the source lint ({why}).")
    else:
        findings, files = src
        for rel, n, msg in findings:
            print(f"::{level} file={diffscope.escape_property(rel)},line={n}::{msg}")
        total += len(findings)
        print(f"Source lint: {files} file(s) read, {len(findings)} finding(s).")

    if site_dir:
        findings, files = site_findings(site_dir, ignores)
        if files == 0:
            print(f"::{level}::No HTML under '{site_dir}'; nothing rendered to scan.")
            total += 1
        for rel, n, msg in findings:
            print(f"::{level} file={diffscope.escape_property(f'{site_dir}/{rel}')},line={n}::{msg}")
        total += len(findings)
        print(f"Rendered output: {files} page(s) scanned, {len(findings)} finding(s).")

    return 1 if fail and total else 0


if __name__ == "__main__":
    sys.exit(main())
