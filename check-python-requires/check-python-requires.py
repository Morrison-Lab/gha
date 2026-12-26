#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
r"""
Flag a Python chunk that imports a package its page never asks reticulate for.

A page whose ``{python}`` chunks run through reticulate gets a fresh Python
environment that holds numpy and the packages the page names in
``reticulate::py_require()``. An import of any other package works on a
machine that happens to have it, and stops the site's build with
``ModuleNotFoundError``. Morrison-Lab/lads#43 is the case: a new example
imported matplotlib, every content check passed, and the preview build failed
28 pages in (gha#2979).

What is flagged: an import in a ``{python}`` chunk of a page, or of a file the
page includes, when no R code of that page names the package in quotes.

Any quoted name counts, not only one inside ``py_require()``, because pages
also pass the names through a variable or a helper of their own. The page's R
code is that of its own ``{r}`` chunks, of the files it includes, of the
scripts those chunks ``source()``, and of the project's ``.Rprofile``.

What is not flagged:

- the standard library, a module of the repository itself, and a package that
  ``provided`` lists (``numpy`` by default);
- a package that a named one brings along, by the table in ``packages.csv``;
- a file with a name or folder that starts with ``_`` and that no page includes,
  since Quarto does not render it;
- a page that Quarto runs with Jupyter, and a page whose R code picks its own
  Python, as with ``use_virtualenv()``;
- a chunk with ``eval: false``, a chunk shown inside a longer fence, and one
  inside an HTML comment;
- an import with ``check-python-requires: allow: <reason>`` in a comment on
  its line or the line before. The reason is required.

A finding is in scope when a pull request adds the import, or adds the include
that brings the import onto the page. A moved import is not exempt, since the
page it moves to may not name the package. A pull request that only deletes a
name from ``py_require()`` adds no line, so it is not seen.

Configuration (environment variables, set by the composite action):
  CPQ_BASE_REF, CPQ_WHOLE_TREE, CPQ_GLOBS, CPQ_PATHS_IGNORE, CPQ_FAIL
    as for the other diff-scoped checks;
  CPQ_PROVIDED
    space-separated packages every page's Python has without asking.
"""

import ast
import csv
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "check-common"))
import diffscope  # noqa: E402
from includes import resolve_include  # noqa: E402
from mdmask import mask_markdown_line  # noqa: E402

DEFAULT_GLOBS = "*.qmd"
DEFAULT_PROVIDED = "numpy"
_DEFAULT_FAIL = True
PACKAGES_CSV = Path(__file__).resolve().parent / "packages.csv"

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
CHUNK_RE = re.compile(r"^\s*\{(python|r)\b([^}]*)\}")
NO_EVAL_RE = re.compile(r"^\s*#\|\s*eval\s*:\s*(?:false|no|off)\s*$", re.I)
NO_EVAL_HEADER_RE = re.compile(r"\beval\s*=\s*(?:FALSE|F)\b")
INCLUDE_RE = re.compile(r"\{\{<\s*include\s+(\S+?)\s*>\}\}")
# The reason after "allow:" is required.
ALLOW_RE = re.compile(r"check-python-requires:\s*allow:\s*\S")
IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([A-Za-z_]\w*)")
QUOTED_RE = re.compile(r"\"([^\"\\\n]*)\"|'([^'\\\n]*)'")
SOURCE_RE = re.compile(r"\bsource\(([^\n]*)")
OWN_PYTHON_RE = re.compile(r"\b(?:use_virtualenv|use_condaenv|use_python|use_miniconda"
                           r"|virtualenv_install|conda_install|py_install)\(")
JUPYTER_RE = re.compile(r"^(?:jupyter\s*:|engine\s*:\s*['\"]?jupyter)")
KNITR_RE = re.compile(r"^(?:engine\s*:\s*['\"]?knitr|knitr\s*:)")


class Import(NamedTuple):
    line: int
    module: str


class PageFile(NamedTuple):
    front: List[str]
    imports: List[Import]
    has_r: bool
    r_code: List[str]
    includes: List[Tuple[int, str]]  # line number and the path as written


class Finding(NamedTuple):
    path: str
    line: int
    package: str
    pages: Tuple[str, ...]


def normalize(name: str) -> str:
    """A package's name as PyPI compares names, without a version or extras."""
    bare = re.split(r"[\s\[<>=!~;@]", name.strip(), maxsplit=1)[0]
    return re.sub(r"[-_.]+", "-", bare).lower()


def read_packages() -> Tuple[Dict[str, Set[str]], Dict[str, Set[str]]]:
    """``({module: packages that hold it}, {package: packages it brings})``."""
    holders: Dict[str, Set[str]] = {}
    brings: Dict[str, Set[str]] = {}
    with PACKAGES_CSV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            brings[row["package"]] = set(filter(None, row["brings"].split(";")))
            for module in filter(None, row["imports"].split(";")):
                holders.setdefault(module, set()).add(row["package"])
    return holders, brings


def with_brought(names: Set[str], brings: Dict[str, Set[str]]) -> Set[str]:
    """``names`` and every package they bring along, directly or not."""
    seen: Set[str] = set()
    todo = list(names)
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo.extend(brings.get(name, ()))
    return seen


def find_imports(code: List[str], first: int) -> List[Import]:
    """The top-level module each import of a chunk names; ``first`` is its first line.

    A chunk that is not plain Python, such as one with a ``%`` magic, is read
    line by line instead.
    """
    try:
        tree = ast.parse("\n".join(code))
    except (SyntaxError, ValueError):
        matches = ((number, IMPORT_RE.match(text)) for number, text in enumerate(code))
        return [Import(first + number, m.group(1)) for number, m in matches if m]
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [Import(first + node.lineno - 1, alias.name.split(".")[0])
                      for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.append(Import(first + node.lineno - 1, node.module.split(".")[0]))
    return found


def allowed(lines: List[str], number: int) -> bool:
    """Whether line ``number`` or the line before holds an allow comment."""
    return any(ALLOW_RE.search(text) for text in lines[max(number - 2, 0):number])


def parse_file(lines: List[str]) -> PageFile:
    """The front matter, imports, R code, and includes of one Quarto file."""
    front: List[str] = []
    imports: List[Import] = []
    r_code: List[str] = []
    has_r = in_comment = False
    fence: Optional[str] = None
    language, start, runs = "", 0, False
    in_front = bool(lines) and lines[0].strip() == "---"
    includes = [(number, m.group(1).strip("\"'")) for number, text in enumerate(lines, 1)
                for m in INCLUDE_RE.finditer(text)]
    for number, text in enumerate(lines, 1):
        if in_front:
            front.append(text)
            in_front = number == 1 or text.strip() not in ("---", "...")
            continue
        mark = FENCE_RE.match(text)
        if fence is None:
            if mark and not in_comment:
                fence = mark.group(1)
                chunk = CHUNK_RE.match(mark.group(2))
                language = chunk.group(1) if chunk else ""
                start = number
                runs = bool(chunk) and not NO_EVAL_HEADER_RE.search(chunk.group(2))
            else:
                in_comment = mask_markdown_line(text, in_comment)[1]
        elif mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
            code = lines[start:number - 1]
            has_r = has_r or language == "r"
            runs = runs and not any(NO_EVAL_RE.match(option) for option in code)
            if runs and language == "r":
                r_code += code
            elif runs and language == "python":
                imports += [i for i in find_imports(code, start + 1) if not allowed(lines, i.line)]
            fence = None
    return PageFile(front, imports, has_r, r_code, includes)


def strip_r_comment(line: str) -> str:
    """An R line without its comment, reading a ``#`` inside quotes as text."""
    masked = QUOTED_RE.sub(lambda m: "x" * len(m.group(0)), line)
    return line[:masked.index("#")] if "#" in masked else line


def quoted(text: str) -> List[str]:
    return [a or b for a, b in QUOTED_RE.findall(text)]


def sourced_code(code: List[str], page: str) -> List[str]:
    """The code of the scripts that a page's R code sources."""
    out: List[str] = []
    for line in code:
        for call in SOURCE_RE.finditer(line):
            path = resolve_include(page, "/".join(quoted(call.group(1))) or ".")
            if path.endswith((".R", ".r")):
                out += [strip_r_comment(text) for text in diffscope.read_lines(path) or []]
    return out


def walk(page: str, files: Dict[str, PageFile], keep: Optional[Dict[str, Set[int]]]
         ) -> Dict[str, bool]:
    """The files a page shows, each with whether an added include brings it in."""
    seen: Dict[str, bool] = {}
    todo = [(page, False)]
    while todo:
        path, new = todo.pop()
        if path not in files or seen.get(path, False) or (path in seen and not new):
            continue
        seen[path] = new
        for number, target in files[path].includes:
            child = resolve_include(page, target)
            if child not in files:
                child = resolve_include(path, target)
            added = keep is not None and number in keep.get(path, ())
            todo.append((child, new or added))
    return seen


def uses_reticulate(page: PageFile, has_r: bool, project: List[str]) -> bool:
    """Whether Quarto runs the page's Python through knitr, so through reticulate."""
    if any(JUPYTER_RE.match(line) for line in page.front):
        return False
    return has_r or any(KNITR_RE.match(line) for line in page.front + project)


def find_all(files: Dict[str, PageFile], keep: Optional[Dict[str, Set[int]]],
             provided: Set[str], modules: Set[str], project: List[str],
             profile: List[str]) -> List[Finding]:
    """Every import that some page does not cover; ``keep`` holds the added lines."""
    holders, brings = read_packages()
    children = {resolve_include(path, target)
                for path, page in files.items() for _, target in page.includes}
    missing: Dict[Tuple[str, int, str], List[str]] = {}
    for page in sorted(set(files) - children):
        if any(part.startswith("_") for part in page.split("/")):
            continue  # Quarto renders no such file by itself
        shown = walk(page, files, keep)
        if not any(files[path].imports for path in shown):
            continue
        if not uses_reticulate(files[page], any(files[p].has_r for p in shown), project):
            continue
        code = [strip_r_comment(line) for path in shown for line in files[path].r_code]
        code += sourced_code(code, page) + profile
        if any(OWN_PYTHON_RE.search(line) for line in code):
            continue
        named = {normalize(name) for line in code for name in quoted(line)}
        have = with_brought(named | provided, brings)
        for path, new in shown.items():
            for line, module in files[path].imports:
                if keep is not None and not new and line not in keep.get(path, ()):
                    continue
                if module in sys.stdlib_module_names or module in modules:
                    continue
                packages = holders.get(module, {normalize(module)})
                if not packages & have:
                    missing.setdefault((path, line, sorted(packages)[0]), []).append(page)
    return [Finding(path, line, package, tuple(pages))
            for (path, line, package), pages in sorted(missing.items())]


def format_message(found: Finding) -> str:
    pages = found.pages[0]
    if len(found.pages) > 1:
        pages += f" and {len(found.pages) - 1} more"
    return (
        f"This chunk imports a package from '{found.package}', and no R code of {pages} "
        f"names it, so the page's Python environment does not hold it and the build "
        f"stops with ModuleNotFoundError. Add it to the page's first R chunk, as in "
        f"reticulate::py_require(\"{found.package}\"). Mark a deliberate use with a "
        f"'# check-python-requires: allow: <reason>' comment.")


def added_lines(base_ref: str, globs: List[str]) -> Optional[Dict[str, Set[int]]]:
    """The added line numbers of each file, or None when there is no diff."""
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"]) if base_ref else None
    if not base or not base.strip():
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              base.strip(), "--", *globs])
    if diff is None:
        return None
    return {path: set(numbered) for path, numbered in diffscope.parse_diff(diff)[0].items()}


def local_modules(tracked: List[str]) -> Set[str]:
    """The names a chunk can import from the repository's own Python files.

    Those are each script's name, and the folder that holds it directly.
    """
    names = set()
    for path in tracked:
        folder, _, script = path.rpartition("/")
        names.add(script[:-len(".py")])
        names.add(folder.rpartition("/")[2])
    return names


def main() -> int:
    globs = os.environ.get("CPQ_GLOBS", "").split() or DEFAULT_GLOBS.split()
    ignores = diffscope.compile_ignores(
        diffscope.split_list(os.environ.get("CPQ_PATHS_IGNORE", "")))
    provided = {normalize(name) for name in
                os.environ.get("CPQ_PROVIDED", DEFAULT_PROVIDED).split()}
    fail = diffscope.env_flag("CPQ_FAIL", _DEFAULT_FAIL)
    whole_tree = diffscope.env_flag("CPQ_WHOLE_TREE", False)
    base_ref = os.environ.get("CPQ_BASE_REF", "").strip()

    paths = diffscope.git_paths(["ls-files", "--", *globs])
    scripts = diffscope.git_paths(["ls-files", "--", "*.py"])
    if paths is None or scripts is None:
        print("::error::Could not list this repository's files with git ls-files.")
        return 2
    keep = None if whole_tree else added_lines(base_ref, globs)
    if keep is None and not whole_tree:
        reason = f"could not diff against '{base_ref}'" if base_ref else "no base-ref given"
        print(f"{'::warning::' if base_ref else ''}Skipping the python-requires check for "
              f"this run ({reason}; not falling back to a whole-tree scan).")
        return 0

    files = {path: parse_file(diffscope.read_lines(path) or [])
             for path in diffscope.existing(paths) if not diffscope.ignored(path, ignores)}
    project = [line for name in ("_quarto.yml", "_quarto-website.yml", "_quarto-book.yml")
               for line in diffscope.read_lines(name) or []]
    profile = [strip_r_comment(line) for line in diffscope.read_lines(".Rprofile") or []]
    findings = find_all(files, keep, provided, local_modules(scripts), project, profile)

    imports = sum(len(page.imports) for page in files.values())
    scope = "whole tree" if whole_tree else f"lines added since {base_ref}"
    print(f"Read {imports} import(s) in {len(files)} file(s) (scope: {scope}).")
    severity = "error" if fail else "warning"
    for found in findings:
        print(f"::{severity} file={diffscope.escape_property(found.path)},"
              f"line={found.line}::{format_message(found)}")
    if not findings:
        print("Every examined import is named on its page.")
        return 0
    print(f"\n{len(findings)} import(s) of a package the page does not ask for.")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
