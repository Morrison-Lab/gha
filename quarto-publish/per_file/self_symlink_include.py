"""Tell the known self-symlink failure of `quarto inspect` from any other."""
import os
import pathlib
import re


def self_symlink_include(project, stderr):
    """Whether STDERR only reports includes that `quarto render` can resolve.

    A project may hold a symlink to itself (`mds -> .`), so that a nested include
    `mds/_subfiles/x.qmd` resolves from the top-level page. `quarto inspect`
    resolves it from the including file instead, and stops on a path such as
    `mds/_subfiles/mds/_subfiles/x.qmd` (gha#1214). That is the case when what
    follows the last `mds/` is a file of the project.
    """
    root = pathlib.Path(project).resolve()
    # realpath, because Path.resolve() raises on a symlink loop before Python 3.13.
    names = [p.name for p in root.iterdir()
             if p.is_symlink() and os.path.realpath(p) == str(root)]
    plain = re.sub(r"\x1b\[[0-9;]*m", "", stderr)
    missing = re.findall(r"readfile\s+['\"]?(.+?)['\"]?\s*$", plain, flags=re.MULTILINE)
    return bool(missing) and all(
        any(f"/{name}/" in f"/{path}"
            and (root / f"/{path}".rpartition(f"/{name}/")[2]).is_file()
            for name in names)
        for path in missing
    )
