"""Run `quarto inspect` and show why it failed."""
import json
import subprocess

from .missing_includes import missing_includes
from .page_relative_include import page_relative_include
from .self_symlink_include import self_symlink_include


def quarto_inspect(project, target):
    """Return `quarto inspect TARGET` as a dict, or None (with its stderr) on failure."""
    result = subprocess.run(
        ["quarto", "inspect", target], cwd=project,
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        # Some sites write includes that only `quarto render` can resolve, so
        # this failure is expected on their pages and is a plain log line: a
        # warning there fails their annotation gate (gha#2239, gha#3251).
        missing = missing_includes(result.stderr)
        expected = (self_symlink_include(project, missing)
                    or page_relative_include(project, missing))
        print(f"{'' if expected else '::warning::'}quarto inspect {target} failed "
              f"(exit {result.returncode}); falling back to the project files.\n"
              f"{result.stderr.strip()}", flush=True)
        return None
    return json.loads(result.stdout)
