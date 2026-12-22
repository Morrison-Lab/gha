#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a function call passed straight to another call in a Python chunk.

The lab's rule (Ezra, 2026-10-09; Morrison-Lab/ai-config's
``shared/coding/avoid-nesting.md``) is that no call's result goes straight into
another call, as in ``f(g(x))``: name the intermediate result, so the data flow
reads top to bottom and each value can be inspected. ``lms``'s
``nested_call_linter()`` checks R code, and Ruff has no such rule for Python
(gha#2434).

What is flagged, in the ``{python}`` chunks of a page: a call that is itself an
argument of another call, by position, by keyword, or unpacked with ``*`` or
``**``. A constructor counts, as ``c(...)`` does in R: ``np.array(list(x))`` and
``fig.update_layout(scene=dict(...))`` nest, while a list, a tuple, or a
``{...}`` literal is not a call.

What is not flagged:

- the steps of a method chain, ``df.query("a > 1").groupby("b").mean()``, which
  is Python's pipe;
- the argument of ``print()`` or ``display()``, since R shows a value without a
  call around it, and the call inside would pass there;
- plotnine's ``aes()`` and ``vars()``, and a polars expression that starts with
  ``pl.col()``, ``pl.lit()``, or ``pl.when()``, because the outer call reads
  them as its own syntax, as in the R rule;
- a call that reaches the outer one through an operator, a comparison, a
  subscript, a comprehension, or an f-string, ``f(a + g(x))``, as in lms;
- a plain ``python`` fence, a chunk shown inside a longer fence, and a chunk
  that Python cannot parse;
- a call with ``check-nested-python-calls: allow: <reason>`` in a comment on
  the outer call's lines or on the line before them. The reason is required.

A finding is in scope when a pull request adds the line that opens the outer
call or any line of the inner one. The rest of the diff model (moved lines
exempt, skip-not-fall-back) comes from ``check-write-idiom``, whose engine this
script reuses. Blocks by default (``CNP_FAIL`` defaults to true).

Configuration (environment variables, set by the composite action):
  CNP_BASE_REF, CNP_GLOBS, CNP_PATHS_IGNORE, CNP_FAIL, CNP_WHOLE_TREE
as for ``check-write-idiom`` (see its docstring).
"""

import ast
import importlib.util
import os
import re
import sys
from pathlib import Path
from typing import Iterator, List, NamedTuple, Optional, Set, Tuple

_ENGINE_PATH = Path(__file__).resolve().parent.parent / "check-write-idiom" / "check-write-idiom.py"
_spec = importlib.util.spec_from_file_location("check_write_idiom_engine", _ENGINE_PATH)
assert _spec is not None and _spec.loader is not None
engine = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engine)

DEFAULT_GLOBS = "*.qmd"
_DEFAULT_FAIL = True
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"check-nested-python-calls:\s*allow:\s*(?!-->)\S")

CHUNK_RE = re.compile(r"^\s*(?:`{3,}|~{3,})\s*\{python[\s,}]")
FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")
# An IPython magic or shell line, which is not Python.
MAGIC_RE = re.compile(r"^(\s*)[%!].*$")
SHOWING_CALLS = {"print", "display"}
# Calls the outer call reads as its own syntax, by the name that starts the chain.
SYNTAX_CALLS = {"aes", "vars", "pl.col", "pl.lit", "pl.when"}

MESSAGE = (
    "'{inner}(...)' is passed straight to '{outer}(...)'. Name the intermediate "
    "result, or write the steps as a method chain, so each value can be read and "
    "inspected (ai-config's avoid-nesting rule, gha#2434). Mark a deliberate use "
    "with a '# check-nested-python-calls: allow: <reason>' comment."
)


class Finding(NamedTuple):
    line: int
    outer: str
    inner: str
    outer_line: int
    end_line: int


def python_chunks(lines: List[str]) -> Iterator[Tuple[int, List[str]]]:
    """``(line number of the first code line, code lines)`` of each chunk."""
    fence = indent = ""
    code: Optional[List[str]] = None
    first = 0
    for number, line in enumerate(lines, 1):
        mark = FENCE_RE.match(line)
        if not fence:
            if mark and not (mark.group(2)[0] == "`" and "`" in mark.group(3)):
                indent, fence = mark.group(1), mark.group(2)
                code = [] if CHUNK_RE.match(line) else None
                first = number + 1
        elif mark and mark.group(2).startswith(fence) and not mark.group(3).strip():
            if code:
                yield first, code
            fence, code = "", None
        elif code is not None:
            code.append(line.removeprefix(indent))


def parse_chunk(code: List[str]) -> Optional[ast.AST]:
    """The chunk's syntax tree, read again without its magic lines if it needs that."""
    for source in (code, [MAGIC_RE.sub(r"\1pass", line) for line in code]):
        try:
            return ast.parse("\n".join(source))
        except (SyntaxError, ValueError):
            continue
    return None


def call_name(call: ast.Call) -> str:
    """The function's name as written, with a chain cut to its last method."""
    func = call.func
    if isinstance(func, ast.Attribute):
        owner = func.value
        return f"{owner.id}.{func.attr}" if isinstance(owner, ast.Name) else func.attr
    return func.id if isinstance(func, ast.Name) else "..."


def is_syntax(call: ast.Call) -> bool:
    """Whether a chain of calls starts with one the outer call interprets."""
    while isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Call):
        call = call.func.value
    name = call_name(call)
    return name in SYNTAX_CALLS or name.split(".")[-1] in ("aes", "vars")


def nested_calls(tree: ast.AST) -> Iterator[Tuple[ast.Call, ast.Call]]:
    """``(outer, inner)`` for each call that is an argument of another."""
    for outer in ast.walk(tree):
        if not isinstance(outer, ast.Call):
            continue
        if isinstance(outer.func, ast.Name) and outer.func.id in SHOWING_CALLS:
            continue
        for arg in [*outer.args, *(keyword.value for keyword in outer.keywords)]:
            inner = arg.value if isinstance(arg, ast.Starred) else arg
            if isinstance(inner, ast.Call) and not is_syntax(inner):
                yield outer, inner


def find_all(lines: List[str]) -> List[Finding]:
    """Every nested call in the page's Python chunks."""
    found: List[Finding] = []
    for first, code in python_chunks(lines):
        tree = parse_chunk(code)
        if tree is None:
            continue
        for outer, inner in nested_calls(tree):
            line = inner.lineno + first - 1
            start, end = outer.lineno + first - 1, (outer.end_lineno or line) + first - 1
            if any(ALLOW_RE.search(text) for text in lines[start - 2:end]):
                continue
            opened = outer.func.end_lineno or outer.lineno
            found.append(Finding(line, call_name(outer), call_name(inner), opened + first - 1,
                                 (inner.end_lineno or inner.lineno) + first - 1))
    return sorted(found)


def scan_file(lines: List[str], keep: Optional[Set[int]] = None) -> Tuple[List[Finding], int]:
    """``([Finding, ...], lines examined)``; ``keep`` holds the added lines."""
    found = [f for f in find_all(lines)
             if keep is None or keep.intersection([f.outer_line, *range(f.line, f.end_line + 1)])]
    return found, len(lines)


scan_file.wants_scope = True


def format_message(finding: Finding) -> str:
    return MESSAGE.format(outer=finding.outer, inner=finding.inner)


def main() -> int:
    os.environ.setdefault("CNP_GLOBS", DEFAULT_GLOBS)
    return engine.main(
        scan=scan_file, prefix="CNP_", name="nested-python-calls",
        clean="No Python chunk passes a call straight to another call.",
        summary="nest a call inside another in a Python chunk.",
        format_finding=format_message, default_fail=_DEFAULT_FAIL)


if __name__ == "__main__":
    sys.exit(main())
