# check-one-function-per-file: allow-multiple
"""Follow the pages and scripts that a page names (gha#1989, gha#2629).

The include walker follows `{{< include >}}` only. A page can also show another
page's content by embedding it (`{{< embed nb.ipynb#plot >}}`) or by reading it
in code (`readLines("NEWS.md")`), and it can read data through a script it
sources. A changed file then reaches a page that never includes it.

A page shows a file's content only through its code, a shortcode, an attribute,
or its front matter, so a name in its prose or a plain link doesn't count
(`code_of`). In code every mention does: an unneeded render costs seconds, and a
missed one leaves an old page published.

`prune-stale-freeze.py` and `plan-incremental-render.py` both ask here, so a
full render and an incremental one agree on which pages a change reaches.
"""

import json
import os
import re
from pathlib import Path

# Files that can run or read another file on a page's behalf. Following every
# kind of file instead is worse: `_quarto.yml` and `.gitignore` name most of a
# repository, so nearly every change then re-runs the pages that name those.
SCRIPT_SUFFIXES = {".r", ".py", ".jl", ".js", ".mjs", ".cjs", ".ts", ".lua",
                   ".sh", ".bash", ".sql", ".stan"}

# A link's target, in Markdown or HTML. One with a quote or a call in it is
# code after an index, such as `readers[[1]](here::here("NEWS.md"))`, so the
# match stops there and the file name stays.
LINK_TARGET_RE = re.compile(r"""\]\((?:<[^<>\n]*>|[^\s()"'<>]*)|\bhref\s*=\s*(?:"[^"\n]*"|'[^'\n]*')""")

# A Python import names a module by its file's stem, or by its directory. It can
# run on in parentheses, follow `:` or `;`, or be a string given to
# `py_run_string()`. `import_module("x")` and R's `import("x")` name one too.
IMPORT_RE = re.compile(
    r"""(?:^|[:;"'])[ \t]*(from[ \t]+[\w.]+[ \t]+import[ \t]*\((?:#.*(?:\n|\Z)|[^)#])*|(?:from|import)[ \t]+.+)"""
    r"""|import\w*[ \t]*\(\s*["']([\w.]+)""", re.M)

# The parts of a page that can show another file: the front matter, a fenced
# block with braces (a chunk, a raw block), inline code that runs, a shortcode,
# an attribute block, a script, and an HTML tag. The fenced blocks are taken
# first, so that a `<` in prose can't run on into a chunk and hide its opener.
# The other patterns each search on their own, so that it can't hide inline code either.
FRONT_MATTER_RE = re.compile(r"\A\ufeff?\s*---[ \t]*\n.*?^(?:---|\.\.\.)[ \t]*$", re.M | re.S)
FENCE_OPEN_RE = re.compile(r"([ \t>]*(?:[-*+]|\d+[.)])?[ \t]*)(`{3,}|~{3,})[ \t]*\{")
FENCE_CLOSE_RE = re.compile(r"([ \t>]*)(`{3,}|~{3,})[ \t]*$")
INLINE_CODE_RES = tuple(re.compile(pattern, re.S) for pattern in (
    r"""(?<!`)(?P<ticks>`+)(?:r|\{\w+\})\s(?:(?!\n[ \t]*\n).)*?(?<!`)(?P=ticks)(?!`)""",
    r"""\{\{<.*?>\}\}""",
    r"""\{[^{}=]*=(?:"[^"\n]*"|'[^'\n]*'|[^{}"'])*\}|\{[^{}=]*=[^{}]*\}""",
    r"""<script\b.*?</script>""",
    r"""<[a-zA-Z][\w-]*(?:\s(?:"[^"\n]*"|'[^'\n]*'|[^<>"'])*)?>|<[a-zA-Z][\w-]*\s[^<>]*>""",
))

PATH_BEFORE_NAME_RE = re.compile(r"[\w./-]*\Z")


def list_named_candidates(repo_root, pruner, also=()):
    """The repository's pages and scripts, ready for `named_files`.

    `also` adds repo-relative paths that git no longer lists, such as a deleted
    file that a page still reads.

    Returns a map from file name to paths, the lengths of the names, a pattern
    that finds where a name can end, and a map from Python module name to
    paths, or None when there is no file.
    """
    candidates = {}
    for path in filter(None, [*pruner.tracked_files(repo_root), *also]):
        if Path(path).suffix.lower() in pruner.PAGE_SUFFIXES | SCRIPT_SUFFIXES:
            candidates.setdefault(os.path.basename(path), set()).add((repo_root / path).resolve())
    if not candidates:
        return None
    suffixes = sorted({Path(name).suffix for name in candidates})
    ends = re.compile("(?:" + "|".join(map(re.escape, suffixes)) + r")(?!\w)")
    modules = {}
    for name, paths in candidates.items():
        if name.endswith(".py"):
            for path in paths:
                stem = path.parent.name if name == "__init__.py" else path.stem
                modules.setdefault(stem, set()).add(path)
    return candidates, sorted({len(name) for name in candidates}), ends, modules


def page_code(text):
    """The code, shortcodes, attributes, and front matter of a page's `text`."""
    front = FRONT_MATTER_RE.match(text)
    code = [front.group()] if front else []
    prose = []
    fence = None  # (its marks, how far right a line that closes it may start)
    for line in text[front.end() if front else 0:].split("\n"):
        if fence:
            code.append(line)
            close = FENCE_CLOSE_RE.match(line)
            if close and close[2].startswith(fence[0]) and len(close[1]) <= fence[1]:
                fence = None
            continue
        opened = FENCE_OPEN_RE.match(line)
        if opened:
            fence = (opened[2], len(opened[1]) + 3)
        (code if opened else prose).append(line)
    prose = "\n".join(prose)
    code += [match.group() for pattern in INLINE_CODE_RES for match in pattern.finditer(prose)]
    return "\n".join(code)


def code_of(path, text):
    """The part of a page or notebook that can show another file's content.

    A script is code throughout, and so is a notebook that doesn't parse.
    """
    suffix = path.suffix.lower()
    if suffix in SCRIPT_SUFFIXES:
        return text
    if suffix != ".ipynb":
        return page_code(text)
    try:
        cells = [(cell["cell_type"], "".join(cell["source"])) for cell in json.loads(text)["cells"]]
    except (ValueError, KeyError, TypeError):
        return text
    return "\n".join(source if kind != "markdown" else code_of(Path("cell.md"), source)
                     for kind, source in cells)


def named_files(text, candidates, bases):
    """The candidate files that `text` names other than as a link's target.

    A path in front of the name leaves the files that it leads to from a
    directory in `bases`, or that end with it. A bare name leaves every file of
    that name, even when one is in such a directory, since code can build the
    directory part, as `file.path(dir, "README.md")` does.
    """
    if candidates is None:
        return set()
    by_name, lengths, ends, modules = candidates
    text = LINK_TARGET_RE.sub(" ", text)
    found = set()
    for groups in IMPORT_RE.findall(text.replace("\\\n", " ")):
        for word in re.findall(r"\w+", " ".join(groups)):
            found |= modules.get(word, set())
    for match in ends.finditer(text):
        end = match.end()
        for length in lengths:
            start = end - length
            if start < 0:
                break
            paths = by_name.get(text[start:end])
            if paths is None or (start and re.match(r"[\w-]", text[start - 1])):
                continue
            folder = PATH_BEFORE_NAME_RE.search(text[max(0, start - 200):start]).group()
            exact = {(base / folder.lstrip("/") / text[start:end]).resolve() for base in bases}
            ending = re.sub(r"\A(?:\.{0,2}/)*", "", folder) + text[start:end]
            found |= {path for path in paths
                      if path in exact or path.as_posix().endswith(ending)} or paths
    return found


def unused_script_naming(name, candidates, used, repo_root):
    """A script that names the file `name` and that no page is known to use.

    A page can load such a script without its file name, as `library(pkg)`
    does, and so read the file unseen. A script under a `.`
    directory, such as `.github/`, belongs to no page.
    """
    for path in sorted(set().union(*candidates[0].values()) - used if candidates else ()):
        if path.suffix.lower() not in SCRIPT_SUFFIXES or not path.is_relative_to(repo_root):
            continue
        relative = path.relative_to(repo_root)
        if any(part.startswith(".") for part in relative.parts):
            continue
        try:
            if name in path.read_text(encoding="utf-8", errors="replace"):
                return relative.as_posix()
        except OSError:
            continue
    return None


def with_named_files(page, files, candidates, project_dir, repo_root, pruner):
    """The page's files plus those they name, followed until nothing is new."""
    files = set(files)
    done = set()
    while files - done:
        current = (files - done).pop()
        done.add(current)
        try:
            text = current.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        bases = (page.parent, current.parent, project_dir, repo_root)
        for named in named_files(code_of(current, text), candidates, bases) - files:
            pruner.dependencies(named, project_dir, files)
    return files
