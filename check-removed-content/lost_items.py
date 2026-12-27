# check-one-function-per-file: allow-multiple
r"""Find ids, functions, and code files that a change removes and that nothing replaces.

The prose rules of check-removed-content read sentences, so they miss a short
div, a function, and a script (gha#1211). Three kinds of item are looked for,
in the whole tree after the change:

* an id, such as ``def-x``, that a div, heading, equation, or chunk label set.
  Another page or site may link to it, and that link then goes nowhere. An id
  counts as kept when something still sets it, or when a file holds it in
  quotes, as ``aliases="def-x"`` and the map of a forwarding script do;
* a function at the top level of an R, Python, or Julia file, unless its name
  starts with ``_``, ``.`` or ``test_``;
* a deleted code file that defined no such function. Git's rename detection
  takes a moved file out of the list.
"""
import re
from typing import Callable, Dict, Iterable, List, NamedTuple, Set

import diffscope

DEFAULT_CODE_GLOBS = "*.R *.r *.py *.jl"
FUNCTION_RE = re.compile(
    r"^(?:async\s+)?def\s+(?!test_)([A-Za-z]\w*)\s*\("
    r"|^function\s+([A-Za-z]\w*!?)\s*\("
    r"|^(?!test_)([A-Za-z][\w.]*)\s*(?:<-|=)\s*(?:function\s*\(|\\\()")
# In a fenced block only a chunk's own label sets an id: a div there is an example.
CHUNK_LABEL_RE = re.compile(r"^\s*(?:(?:#|//|%%)\|\s*label:|`{3,}\s*\{)")


class Lost(NamedTuple):
    path: str
    line: int
    kind: str  # "id", "function" or "file"
    name: str


def function_name(line: str) -> str:
    """The function that a line of code starts to define, or ''."""
    m = FUNCTION_RE.match(line)
    return next(filter(None, m.groups())) if m else ""


def grep(names: Iterable[str], pathspecs: Iterable[str] = ()) -> List[str]:
    """The lines at HEAD that hold any of ``names``; git exits 1 when none does."""
    patterns = [arg for name in names for arg in ("-e", name)]
    out = diffscope.run_git(["grep", "-hIF", *patterns, "HEAD", "--", *pathspecs])
    return (out or "").splitlines()


def is_quoted(name: str, lines: List[str]) -> bool:
    """Whether a line holds ``name`` in quotes, alone or in a list of names."""
    pattern = re.compile(rf"([\"'])(?:[\w-]+[\s,]+)*{re.escape(name)}(?:[\s,]+[\w-]+)*\1")
    return any(pattern.search(line) for line in lines)


def lost_ids(removed: List, targets: Callable[[List[str]], Set[str]],
             fenced: Dict[str, Set[int]]) -> List[Lost]:
    """The ids that a removed line set and that nothing at HEAD keeps."""
    before: Dict[str, Lost] = {}
    for path, line, text in removed:
        if line in fenced.get(path, ()) and not CHUNK_LABEL_RE.match(text):
            continue
        for name in targets([text]):
            before.setdefault(name, Lost(path, line, "id", name))
    if not before:
        return []
    now = grep(before)
    kept = targets(now)
    return [item for name, item in before.items()
            if name not in kept and not is_quoted(name, now)]


def lost_code(removed: List, deleted: Dict[str, bool], globs: List[str]) -> List[Lost]:
    """The functions gone from every code file, and the deleted files that had none."""
    before: Dict[str, Lost] = {}
    had: Set[str] = set()  # files that lost a function
    for path, line, text in removed:
        name = function_name(text)
        if name:
            had.add(path)
            before.setdefault(name, Lost(path, line, "function", name))
    # A notebook page can take over a function, so the pages are searched too.
    now = {function_name(t) for t in grep(before, [*globs, "*.qmd"])} if before else set()
    files = [Lost(path, 1, "file", path) for path in deleted if path not in had]
    return [item for name, item in before.items() if name not in now] + files


def by_path(items: List[Lost], excused: Callable[[str], bool]) -> Dict[tuple, List[Lost]]:
    """The items grouped by file and kind, without those that ``excused`` accepts."""
    groups: Dict[tuple, List[Lost]] = {}
    for item in items:
        if not excused(item.name):
            groups.setdefault((item.path, item.kind), []).append(item)
    return groups


def listing(items: List[Lost], most: int = 5) -> str:
    """The names of up to ``most`` items, and how many more there are."""
    names = ", ".join(f"'{item.name}'" for item in items[:most])
    more = len(items) - most
    return f"{names} and {more} more" if more > 0 else names
