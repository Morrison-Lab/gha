"""Tell a page-relative include, which only `quarto inspect` misses, from any other failure."""
import pathlib


def page_relative_include(project, stderr_paths):
    """Whether every one of STDERR_PATHS is an include that `quarto render` can resolve.

    A subfile may write its includes from the page's folder: in lds,
    `chapters/_subfiles/a/_x.qmd` includes `_subfiles/b/_y.qmd`. `quarto render`
    resolves that from the page, in `chapters/`. `quarto inspect` resolves it
    from the subfile, and stops on `chapters/_subfiles/a/_subfiles/b/_y.qmd`
    (gha#3251). That is the case when the path splits into the subfile's folder
    and an include that is a file when read from the folder of a page above it.
    """
    root = pathlib.Path(project).resolve()
    return bool(stderr_paths) and all(
        _resolves_from_a_page(root, root / path) for path in stderr_paths)


def _resolves_from_a_page(root, missing):
    folders = [folder for folder in missing.parents
               if folder != root and root in folder.parents and folder.is_dir()]
    return any((above / missing.relative_to(folder)).is_file()
               for folder in folders
               for above in folder.parents
               if (above == root or root in above.parents) and _holds_a_page(above))


def _holds_a_page(folder):
    return any(not page.name.startswith("_") for page in folder.glob("*.qmd"))
