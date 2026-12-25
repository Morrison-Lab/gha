"""Copies of a Quarto project, so that several renders can run at once."""
import contextlib
import pathlib
import shutil
import tempfile


@contextlib.contextmanager
def project_copies(project, output_dir, count):
    """Yield COUNT copies of PROJECT without its rendered site; delete them after.

    Two Quarto processes in one project write the same `.quarto`, `site_libs` and
    intermediate files. The copies sit beside the project, so a path that leaves
    the project (`../shared/macros.qmd`) still resolves. The history (`.git`) is
    linked, not copied, because it can be larger than the site. Symlinks stay
    symlinks: a lab site links to itself (`mds -> .`), and following that never ends.
    """
    project = pathlib.Path(project).resolve()
    left_out = {project / ".git", (project / output_dir).resolve()}
    prefix = f".render-copy-{project.name}-"

    def skipped(folder, names):
        return [name for name in names if pathlib.Path(folder, name) in left_out]

    # A cancelled job is killed before it can delete its own.
    for stale in project.parent.glob(f"{prefix}*"):
        shutil.rmtree(stale, ignore_errors=True)
    copies = []
    try:
        for _ in range(count):
            copy = pathlib.Path(tempfile.mkdtemp(prefix=prefix, dir=project.parent))
            copies.append(copy)
            shutil.copytree(project, copy, symlinks=True, ignore=skipped, dirs_exist_ok=True)
            if (project / ".git").exists():
                (copy / ".git").symlink_to(project / ".git")
        yield copies
    finally:
        for copy in copies:
            shutil.rmtree(copy, ignore_errors=True)
