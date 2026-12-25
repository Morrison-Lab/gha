"""Bring the pages rendered in a project copy back to the project."""
import pathlib
import shutil

from per_file.file_formats import FILE_SUFFIXES


def collect_from_copy(copy, copy_output, project, output_dir, pages):
    """Copy the document files and the frozen results of PAGES from COPY to PROJECT.

    COPY_OUTPUT and OUTPUT_DIR are the output directories, relative to COPY and
    PROJECT. Only document files (PDF, Word and so on) come back. A one-page render
    also writes a search index, a sitemap and the like for that page alone, and
    those would replace the whole site's.
    """
    copy, project = pathlib.Path(copy), pathlib.Path(project)
    rendered = copy / copy_output
    for path in rendered.rglob("*"):
        if path.suffix in FILE_SUFFIXES and path.is_file():
            target = project / output_dir / path.relative_to(rendered)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    for rel in pages:
        frozen = pathlib.Path("_freeze", rel).with_suffix("")
        if (copy / frozen).is_dir():
            shutil.copytree(copy / frozen, project / frozen, symlinks=True, dirs_exist_ok=True)
