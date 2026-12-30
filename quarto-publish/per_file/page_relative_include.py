"""Tell a page-relative include, which only `quarto inspect` misses, from any other failure."""
import pathlib

from .resolves_from_a_page import resolves_from_a_page


def page_relative_include(project, stderr_paths):
    """Whether every one of STDERR_PATHS is an include that `quarto render` can resolve.

    A subfile may write its includes from the page's folder: in lds,
    `chapters/_subfiles/a/_x.qmd` includes `_subfiles/b/_y.qmd`. `quarto render`
    resolves that from the page, in `chapters/`. `quarto inspect` resolves it
    from the subfile, and stops on `chapters/_subfiles/a/_subfiles/b/_y.qmd`
    (gha#3251).
    """
    root = pathlib.Path(project).resolve()
    return bool(stderr_paths) and all(
        resolves_from_a_page(root, root / path) for path in stderr_paths)
