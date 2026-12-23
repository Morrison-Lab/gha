"""Clone the sites that come before this one in the course sequence (gha#2473).

A check that declares a ``prior-repos`` input clones them here, in its own
script, so the ``content-checks`` bundle and ``run-caller-checks.py`` can give
it that input like any other, with no clone step in a workflow.
"""

import os
import re
import subprocess
from pathlib import Path
from typing import List

GITHUB = "https://github.com"
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*/(?!\.+$)[A-Za-z0-9_.-]+")


def clone_sites(repos: List[str], parent: Path) -> List[str]:
    """Clone each public ``owner/name`` under ``parent``; the clones' paths.

    Each is the tip of its default branch, without submodules. Raises
    ValueError on a name that is not ``owner/name``, before it clones any, and
    on a clone that fails.
    """
    for repo in repos:
        if not REPO.fullmatch(repo):
            raise ValueError(f"prior-repos entry '{repo}' is not owner/name")
    dirs = []
    # Ask for no password: a private or misspelled name fails instead.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    for repo in dict.fromkeys(repos):
        dest = parent / repo
        done = subprocess.run(["git", "clone", "--quiet", "--depth", "1", f"{GITHUB}/{repo}.git", str(dest)],
                              capture_output=True, text=True, check=False, env=env)
        if done.returncode:
            reason = " ".join((done.stderr or done.stdout).split())
            raise ValueError(f"could not clone the prior-repos entry '{repo}': {reason}")
        dirs.append(str(dest))
    return dirs
