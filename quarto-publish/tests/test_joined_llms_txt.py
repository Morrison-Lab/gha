# check-one-function-per-file: allow-multiple
"""render-per-file.py keeps every html page in llms.txt (gha#3195)."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "render-per-file.py"

# Like Quarto, a one-page html render writes llms.txt only when there is none.
QUARTO = """#!/usr/bin/env bash
set -euo pipefail
if [ "$1" = inspect ]; then
  if [ "$2" = . ]; then
    python3 -c 'import json, sys; print(json.dumps({"files": {"input": sys.argv[1:]}}))' "$PWD"/page*.qmd
  else
    echo '{"formats": {"html": {}, "revealjs": {}}}'
  fi
  exit 0
fi
page="${2%.qmd}"
[ "$page" != "${FAILS:-}" ] || exit 1
mkdir -p "$6"
if [ ! -f "$6/llms.txt" ]; then
  printf '# Site\\n\\n## Pages\\n\\n' > "$6/llms.txt"
  if [ "$4" = html ]; then
    printf -- '- [%s](https://x/%s.llms.md)\\n' "$(cat "$2")" "$page" >> "$6/llms.txt"
  fi
fi
"""


@pytest.fixture
def render(tmp_path):
    """Render a three-page project; return the run and the llms.txt lines that list a page."""
    project, bin_dir = tmp_path / "project", tmp_path / "bin"
    project.mkdir()
    bin_dir.mkdir()
    for i in range(3):
        (project / f"page{i}.qmd").write_text(f"Page {i}")
    (bin_dir / "quarto").write_text(QUARTO)
    (bin_dir / "quarto").chmod(0o755)

    def run(formats="html", old=None, **env):
        listing = project / "_site" / "llms.txt"
        if old is not None:
            listing.parent.mkdir()
            listing.write_text(old)
        result = subprocess.run(
            ["python3", str(SCRIPT), ".", "_site", *formats.split()], cwd=project,
            capture_output=True, text=True, check=False,
            env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", **env})
        return result, [line for line in listing.read_text().splitlines() if line.startswith("- [")]

    return run


def item(i, title=None):
    return f"- [{title or f'Page {i}'}](https://x/page{i}.llms.md)"


@pytest.mark.parametrize("formats", ["html", "html revealjs"])
def test_every_page_is_listed(render, formats):
    result, items = render(formats)
    assert result.returncode == 0, result.stdout + result.stderr
    assert items == [item(0), item(1), item(2)]


def test_a_restored_site_gets_the_new_page_and_the_new_title(render):
    old = "\n".join(["# Site", "", "## Pages", "", "- [Kept](https://x/kept.llms.md)", item(1, "Old title"), ""])
    _, items = render(old=old)
    assert items == ["- [Kept](https://x/kept.llms.md)", item(1), item(0), item(2)]


def test_a_failed_page_keeps_the_entries_before_it(render):
    result, items = render(FAILS="page1")
    assert result.returncode == 1
    assert items == [item(0), item(2)]
