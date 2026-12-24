"""Keep a page's frozen html result while its slides render."""
import contextlib
import pathlib
import shutil
import tempfile

from per_file.is_slides import is_slides


@contextlib.contextmanager
def kept_frozen_page(project, rel, fmt):
    """Restore REL's frozen results after a slides render.

    Quarto files a frozen result by output extension, so html and revealjs
    share `execute-results/html.json`, and a one-page render always executes.
    A revealjs run hides code by default, so its result would leave the html
    page with no code in the next full render (gha#2540). That holds for a page
    that declares only slides too, since `--to html` on a project renders every
    page. Dropping the slides' result loses nothing: a one-page render never
    reads one.
    """
    if not is_slides(fmt):
        yield
        return
    frozen = pathlib.Path(project, "_freeze", rel).with_suffix("")
    with tempfile.TemporaryDirectory() as stash:
        saved = pathlib.Path(stash, "page")
        if frozen.is_dir():
            shutil.copytree(frozen, saved, symlinks=True)
        try:
            yield
        finally:
            shutil.rmtree(frozen, ignore_errors=True)
            if saved.is_dir():
                shutil.copytree(saved, frozen, symlinks=True)
