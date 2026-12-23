"""Whether a page's formats may run its slides before its html."""
import pathlib

from per_file.front_matter import front_matter
from per_file.load_yaml import load_yaml
from per_file.ordered_formats import ordered_formats


def slides_before_html(project, rel):
    """True when the page or a `_metadata.yml` above it can put slides first.

    This only picks the pages worth a `quarto inspect`, which gives the real
    order, so it reads the names in both orders the two files could merge in.
    """
    shared = []
    folder = pathlib.Path(project)
    for part in ("", *pathlib.PurePath(rel).parent.parts):
        folder = folder / part
        for name in ("_metadata.yml", "_metadata.yaml"):
            if (folder / name).exists():
                shared += ordered_formats(load_yaml(folder / name))
    own = ordered_formats(front_matter(pathlib.Path(project, rel)))
    for names in (shared + own, own + shared):
        slides = [i for i, n in enumerate(names) if n.endswith("revealjs")]
        html = [i for i, n in enumerate(names) if n.endswith("html")]
        if slides and html and slides[0] < html[-1]:
            return True
    return False
