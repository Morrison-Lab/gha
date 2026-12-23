# check-one-function-per-file: allow-multiple
"""The `PAGE_DEPENDENCIES` pairs, read the same way by both freeze scripts.

`plan-incremental-render.py` and `prune-stale-freeze.py` each decide which
pages a change makes stale. When only the first read these pairs, a full
render reused the frozen results of a page it had called stale (gha#2541).
"""

import fnmatch
from pathlib import Path


def patterns(value):
    return [line.strip() for line in (value or "").splitlines() if line.strip()]


def matches(path, globs):
    """Whether `path` matches a glob; a trailing `/` matches a directory prefix."""
    for glob in globs:
        if glob.endswith("/"):
            if path.startswith(glob) or f"/{glob}" in f"/{path}":
                return True
        elif fnmatch.fnmatch(path, glob) or fnmatch.fnmatch(Path(path).name, glob):
            return True
    return False


def page_dependencies(value):
    """Parse `<glob> <page>` lines into (glob, page) pairs; a malformed line fails."""
    pairs = []
    for line in patterns(value):
        fields = line.split()
        if len(fields) != 2:
            raise ValueError(f"PAGE_DEPENDENCIES line is not '<glob> <page>': {line!r}")
        pairs.append((fields[0], fields[1]))
    return pairs


def declared_pages(path, pairs, project_dir):
    """The pages, as resolved paths, that `pairs` declares for a changed path."""
    return {(project_dir / page).resolve()
            for glob, page in pairs if matches(path, [glob])}
