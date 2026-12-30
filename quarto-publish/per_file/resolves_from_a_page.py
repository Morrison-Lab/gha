"""Look for a missing include in the folders of the pages above it."""
from .holds_a_page import holds_a_page


def resolves_from_a_page(root, missing):
    """Whether MISSING is a subfile's folder plus an include that a page's folder holds.

    MISSING is split at each folder that exists, which could be the folder of
    the subfile. What follows it is then the include as written, and it must
    name a file when read from a folder above that holds a page, within ROOT.
    """
    folders = [folder for folder in missing.parents
               if root in folder.parents and folder.is_dir()]
    return any((above / missing.relative_to(folder)).is_file()
               for folder in folders
               for above in folder.parents
               if (above == root or root in above.parents) and holds_a_page(above))
