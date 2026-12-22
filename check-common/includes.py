# check-one-function-per-file: allow-multiple
"""Resolve the path an `include` shortcode names (gha#1856, gha#2264)."""

import os


def resolve_include(including: str, target: str) -> str:
    """The repository path an include shortcode in ``including`` names.

    Quarto resolves a nested include against the top-level page that renders
    it, not against the including subfile (gha#2264), and that page sits in
    the subfile's directory or one of its ancestors. So the candidates are the
    target joined to each of those directories, nearest first, up to the
    repository root; the first that exists wins. A path through a symlink
    (mds's ``mds -> .``) is resolved to the tracked file it names, so it
    matches the paths ``git ls-files`` gives. With no candidate on disk, the
    nearest one is returned, as before.
    """
    if target.startswith("/"):
        candidates = [target.lstrip("/")]
    else:
        candidates = []
        directory = os.path.dirname(including)
        while True:
            candidates.append(os.path.join(directory, target))
            parent = os.path.dirname(directory)
            # An absolute path ends at "/", whose parent is itself.
            if not directory or parent == directory:
                break
            directory = parent
    for candidate in candidates:
        path = os.path.normpath(candidate)
        if os.path.isfile(path):
            return _tracked_path(path)
    return os.path.normpath(candidates[0])


def _tracked_path(path: str) -> str:
    """``path`` with symlinks resolved, relative to the working directory.

    A path that resolves outside the working directory is kept as written.
    """
    real = os.path.relpath(os.path.realpath(path), os.path.realpath(os.curdir))
    if real == os.pardir or real.startswith(os.pardir + os.sep):
        return path
    return real
