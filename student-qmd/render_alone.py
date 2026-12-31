#!/usr/bin/env python3
"""Render each student .qmd file alone, in an empty directory outside the repository.

A student renders the file on their own machine, outside the project, so
anything it still needs from the repository fails here rather than there.
One `quarto render` call takes them all, because starting Quarto costs more
than rendering one of these files (gha#2702). Quarto renders each file in its
own directory, and stops with an error at the first that fails.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def render_alone(list_file: Path, render_to: str) -> int:
    """Render the files that `list_file` names, one path per line; return Quarto's exit code."""
    quarto = shutil.which("quarto")
    if quarto is None:
        print("::error::quarto is not on PATH, so the student files cannot be rendered")
        return 1
    with tempfile.TemporaryDirectory() as scratch:
        copies = []
        for i, name in enumerate(list_file.read_text(encoding="utf-8").splitlines()):
            alone = Path(scratch, str(i))
            alone.mkdir()
            copies.append(shutil.copy(name, alone))
        # Away from the repository, whose _quarto.yml a render there would read.
        away = Path(scratch, "cwd")
        away.mkdir()
        return subprocess.run([quarto, "render", *copies, "--to", render_to], cwd=away, check=False).returncode


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--list-file", required=True, type=Path, help="the files' paths, one per line")
    parser.add_argument("--render-to", default="html")
    args = parser.parse_args()
    sys.exit(render_alone(args.list_file, args.render_to))
