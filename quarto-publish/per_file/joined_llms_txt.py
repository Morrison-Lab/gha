"""Keep llms.txt complete while one page renders to html."""
import contextlib
import pathlib

from per_file.merge_llms_txt import merge_llms_txt


@contextlib.contextmanager
def joined_llms_txt(project, output_dir, fmt):
    """Add the page rendered inside the block to the site's llms.txt.

    A one-page `quarto render` writes llms.txt only when there is none, so a
    site rendered one page at a time listed its first page alone (gha#3195).
    Setting the file aside makes Quarto write an entry for this page. The two
    are then joined, and an entry that both hold takes its new title. Only the
    html render writes entries, so another format is left alone.
    """
    listing = pathlib.Path(project, output_dir, "llms.txt")
    if fmt != "html" or not listing.is_file():
        yield
        return
    before = listing.read_text(encoding="utf-8")
    listing.unlink()
    try:
        yield
    finally:
        texts = [before]
        if listing.is_file():
            texts.append(listing.read_text(encoding="utf-8"))
        listing.parent.mkdir(parents=True, exist_ok=True)
        listing.write_text(merge_llms_txt(texts), encoding="utf-8")
