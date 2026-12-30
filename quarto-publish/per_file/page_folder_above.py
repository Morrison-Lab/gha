"""Find the folder of the pages that a subfile belongs to."""


def page_folder_above(root, path):
    """Return the nearest folder above PATH, within ROOT, that holds a page, or None.

    A page is a .qmd file that Quarto renders by default: neither its name nor
    the name of a folder between it and ROOT starts with `_` or `.`.
    """
    for folder in path.parents:
        if folder != root and root not in folder.parents:
            return None
        names = folder.relative_to(root).parts
        if not any(name.startswith(("_", ".")) for name in names) and any(
                not page.name.startswith(("_", ".")) for page in folder.glob("*.qmd")):
            return folder
    return None
