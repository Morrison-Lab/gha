"""Tell a folder of pages from a folder of subfiles."""


def holds_a_page(folder):
    """Whether FOLDER directly holds a .qmd file that Quarto renders as a page."""
    return any(not page.name.startswith("_") for page in folder.glob("*.qmd"))
