"""The `.qmd` files under a project."""
import os

SKIPPED = {"node_modules", "renv"}


def source_pages(project):
    """Paths relative to PROJECT, without files Quarto never takes as inputs."""
    found = []
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if not d.startswith(("_", ".")) and d not in SKIPPED]
        found += [os.path.relpath(os.path.join(root, name), project) for name in files
                  if name.endswith(".qmd") and not name.startswith(("_", "."))]
    return sorted(found)
