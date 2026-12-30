"""Look for a missing include in the folder of the pages above it."""
from .page_folder_above import page_folder_above


def resolves_from_a_page(root, missing):
    """Whether MISSING is a subfile's folder plus an include that the page's folder holds.

    MISSING is split at each folder below the page's folder that exists, since
    any of them could be the subfile's. What follows it is then the include as
    written, and it must name a file when read from the page's folder.
    """
    pages = page_folder_above(root, missing)
    if pages is None:
        return False
    return any((pages / missing.relative_to(folder)).is_file()
               for folder in missing.parents
               if pages in folder.parents and folder.is_dir())
