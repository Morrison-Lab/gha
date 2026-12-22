"""Run `quarto inspect` and show why it failed."""
import json
import subprocess

from .self_symlink_include import self_symlink_include


def quarto_inspect(project, target):
    """Return `quarto inspect TARGET` as a dict, or None (with its stderr) on failure."""
    result = subprocess.run(
        ["quarto", "inspect", target], cwd=project,
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        # The self-symlink failure is expected on every page of some sites, so
        # it is a plain log line: a warning there fails their annotation gate
        # (gha#2239).
        expected = self_symlink_include(project, result.stderr)
        print(f"{'' if expected else '::warning::'}quarto inspect {target} failed "
              f"(exit {result.returncode}); falling back to the project files.\n"
              f"{result.stderr.strip()}", flush=True)
        return None
    return json.loads(result.stdout)
