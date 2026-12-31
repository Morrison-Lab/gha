# check-one-function-per-file: allow-multiple
"""How the Python checks run Ruff, find its configuration, and pick their lines."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set

import diffscope

DEFAULT_CONFIG = "ruff.toml"
# A copy of Morrison-Lab/psc's python/ruff.toml.
LAB_CONFIG = Path(__file__).resolve().parent.parent / "check-python-qmd-chunks" / "ruff.toml"
# Rules that code run by a page cannot satisfy; check-python-qmd-chunks says why.
PAGE_IGNORES = "D1,E402,I001,B018,E703,F821,F401"


class CannotRun(Exception):
    """Ruff is missing or stopped before it linted."""


def ruff_command() -> List[str]:
    """How to start Ruff: this Python's own copy, or the one on PATH."""
    if importlib.util.find_spec("ruff"):
        return [sys.executable, "-m", "ruff"]
    if shutil.which("ruff"):
        return ["ruff"]
    raise CannotRun("Ruff is not installed (python3 -m pip install ruff)")


def find_config(named: str) -> Path:
    """The named configuration, or the lab's when the default one is absent."""
    named = named.strip() or DEFAULT_CONFIG
    if Path(named).is_file():
        return Path(named)
    if named != DEFAULT_CONFIG:
        raise CannotRun(f"Ruff configuration '{named}' not found.")
    return LAB_CONFIG


def run_ruff(paths: List[str], config: Path, *options: str) -> List[dict]:
    """Ruff's findings in the files, as its JSON output gives them."""
    done = subprocess.run(
        [*ruff_command(), "check", "--config", str(config), *options,
         "--output-format", "json", "--no-cache", "--", *paths],
        capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode not in (0, 1):
        raise CannotRun(f"Ruff failed: {done.stderr.strip()}")
    return json.loads(done.stdout or "[]")


def wanted_lines(base_ref: str, whole_tree: bool, globs: List[str]
                 ) -> Optional[Dict[str, Optional[Set[int]]]]:
    """Each file to lint, with its added lines (None for all); None when nothing can be compared."""
    if whole_tree:
        return {path: None for path in diffscope.git_paths(["ls-files", "--", *globs]) or []}
    base = diffscope.run_git(["merge-base", base_ref, "HEAD"]) if base_ref else None
    if not base:
        return None
    diff = diffscope.run_git(["diff", "-U0", "--no-color", "--no-ext-diff",
                              base.strip(), "--", *globs])
    if diff is None:
        return None
    # Only the exact text counts as moved. The indent is part of Python's syntax,
    # so a line that lost it is judged, a whole chunk that leaves a list item
    # included (gha#3175), and `table["key"](x)` is a call, not a link.
    added, deleted = diffscope.parse_diff(diff)
    return {path: {n for n, text in numbered.items() if text.strip() and not deleted.exactly(text)}
            for path, numbered in added.items()}
