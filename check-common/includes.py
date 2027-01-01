# check-one-function-per-file: allow-multiple
"""Resolve the path an `include` shortcode names (gha#1856, gha#2264)."""

import os
from typing import Iterator, Optional


def include_folders(including: str, root: str = "",
                    page: Optional[str] = None) -> Iterator[str]:
    """The folders to look in for a file that ``including`` includes.

    This is for a path with no leading ``/``. Quarto 1.11.10 reads such a path,
    one written in a subfile too, from the folder of the page that it renders,
    and fails when the file is not there. So the folder of ``page`` comes first
    when the caller knows the page. The folder of ``including`` and each one
    above it, up to ``root``, follow: when the page is not known, one of them is
    usually the page's (gha#2264).
    """
    if page is not None:
        yield os.path.dirname(page)
    folder = os.path.dirname(including)
    while True:
        yield folder
        parent = os.path.dirname(folder)
        # An absolute path ends at "/", whose parent is itself.
        if folder in ("", root) or parent == folder:
            break
        folder = parent


def include_paths(target: str, current: str, root: str,
                  page: Optional[str] = None) -> Iterator[str]:
    """Each path that an include in ``current`` may name, the likeliest first.

    Quarto reads a target that starts with ``/`` from the project root, and
    ``os.path.join`` would read it from the filesystem root (gha#2402). It reads
    any other target from the folder of ``page``, the page being expanded.
    """
    folders = ((root,) if target.startswith("/")
               else include_folders(current, root, page))
    for folder in folders:
        yield os.path.normpath(os.path.join(folder, target.lstrip("/")))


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
        candidates = [os.path.join(folder, target)
                      for folder in include_folders(including)]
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
