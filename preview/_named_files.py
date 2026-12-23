# check-one-function-per-file: allow-multiple
"""Follow the pages and scripts that a page names, for a publish (gha#1989).

The include walker follows `{{< include >}}` only. A page can also show another
page's content by embedding it (`{{< embed nb.ipynb#plot >}}`) or by reading it
in code (`readLines("NEWS.md")`), and it can read data through a script it
sources. A changed file then reaches a page that never includes it.

A plain link shows none of the target's content, so its target doesn't count.
Every other mention does: an unneeded render costs seconds, and a missed one
leaves an old page published.
"""

import os
import re
from pathlib import Path

SCRIPT_SUFFIXES = {".r", ".py", ".jl", ".js", ".mjs", ".ts", ".lua", ".sh", ".sql", ".stan"}

# A link's target, in Markdown or HTML. One with a quote or a call in it is
# code after an index, such as `readers[[1]](here::here("NEWS.md"))`, so the
# match stops there and the file name stays.
LINK_TARGET_RE = re.compile(r"""\]\((?:<[^<>\n]*>|[^\s()"'<>]*)|\bhref\s*=\s*(?:"[^"\n]*"|'[^'\n]*')""")

PATH_BEFORE_NAME_RE = re.compile(r"[\w./-]*\Z")


def list_named_candidates(repo_root, pruner):
    """The repository's pages and scripts, ready for `named_files`.

    Returns a map from file name to paths, the lengths of the names, and a
    pattern that finds where a name can end, or None when there is no file.
    """
    listed = pruner.git("ls-files", "-z", cwd=repo_root) or ""
    candidates = {}
    for path in filter(None, listed.split("\0")):
        if Path(path).suffix.lower() in pruner.PAGE_SUFFIXES | SCRIPT_SUFFIXES:
            candidates.setdefault(os.path.basename(path), set()).add((repo_root / path).resolve())
    if not candidates:
        return None
    suffixes = sorted({Path(name).suffix for name in candidates})
    ends = re.compile("(?:" + "|".join(map(re.escape, suffixes)) + r")(?!\w)")
    return candidates, sorted({len(name) for name in candidates}), ends


def named_files(text, candidates, bases):
    """The candidate files that `text` names other than as a link's target.

    A path in front of the name leaves the files that it leads to from a
    directory in `bases`, or that end with it. A bare name leaves every file of
    that name, even when one is in such a directory, since code can build the
    directory part, as `file.path(dir, "README.md")` does.
    """
    if candidates is None:
        return set()
    by_name, lengths, ends = candidates
    text = LINK_TARGET_RE.sub(" ", text)
    found = set()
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

    A page can load such a script without its file name, as `import utils` or
    `library(pkg)` does, and so read the file unseen. A script under a `.`
    directory, such as `.github/`, belongs to no page.
    """
    for path in sorted(set().union(*candidates[0].values()) - used if candidates else ()):
        if path.suffix.lower() not in SCRIPT_SUFFIXES or not path.is_relative_to(repo_root):
            continue
        relative = path.relative_to(repo_root)
        if any(part.startswith(".") for part in relative.parts):
            continue
        try:
            if name in path.read_text(encoding="utf-8"):
                return relative.as_posix()
        except (OSError, UnicodeDecodeError):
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
            text = current.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        bases = (page.parent, current.parent, project_dir, repo_root)
        for named in named_files(text, candidates, bases) - files:
            pruner.dependencies(named, project_dir, files)
    return files
