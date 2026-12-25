# check-one-function-per-file: allow-multiple
"""PER_FILE_JOBS: render-per-file.py renders several pages at once (gha#2869)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "render-per-file.py"

# `quarto render PAGE --to pdf --output-dir OUT`, run in the project or a copy.
# With MEET=N, renders in a copy wait until N of them have started.
QUARTO = """#!/usr/bin/env bash
set -euo pipefail
if [ "$1" = inspect ]; then
  if [ "$2" = . ]; then
    python3 -c 'import json, sys; print(json.dumps({"files": {"input": sys.argv[1:]}}))' "$PWD"/page*.qmd
  elif [ "$2" = "${DOCX_ONLY:-}.qmd" ]; then
    echo '{"formats": {"docx": {}}}'
  else
    echo '{"formats": {"html": {}, "pdf": {}}}'
  fi
  exit 0
fi
page="${2%.qmd}"
echo "$PWD $page $4" >> "$CALLS"
if [ "$PWD" != "$PROJECT" ]; then
  [ ! -e _site ] || { echo "the copy holds the old site"; exit 1; }
  [ ! -d macros ] || [ -e macros/.git ] || { echo "the submodule lost its .git"; exit 1; }
  touch "$MEETING/$page"
  for _ in $(seq 100); do
    [ "$(ls "$MEETING" | wc -l)" -lt "${MEET:-0}" ] || break
    sleep 0.05
  done
  [ "$(ls "$MEETING" | wc -l)" -ge "${MEET:-0}" ] || { echo "rendered alone"; exit 1; }
  [ "$page" != "${FAILS_IN_COPY:-}" ] || { echo "WARN: side by side"; exit 1; }
fi
[ "$page" != "${FAILS:-}" ] || { echo "real error on $page"; exit 1; }
mkdir -p "$6" "_freeze/$page/execute-results"
cat ../shared.txt > "$6/$page-handout.pdf"
echo "$page only" > "$6/search.json"
echo "$page" > "_freeze/$page/execute-results/tex.json"
"""


@pytest.fixture
def site(tmp_path):
    """A project holding a rendered site, and a function that renders its PDFs."""
    project = tmp_path / "work" / "project"
    (project / "_site").mkdir(parents=True)
    (project / "_site" / "search.json").write_text("whole site")
    (project / "self").symlink_to(".")
    (project / "macros").mkdir()
    (project / "macros" / ".git").write_text("gitdir: ../.git/modules/macros")
    (project.parent / "shared.txt").write_text("shared")
    for i in range(5):
        (project / f"page{i}.qmd").write_text("---\ntitle: x\n---\n")
    bin_dir, meeting = tmp_path / "bin", tmp_path / "meeting"
    bin_dir.mkdir()
    meeting.mkdir()
    (bin_dir / "quarto").write_text(QUARTO)
    (bin_dir / "quarto").chmod(0o755)
    calls = tmp_path / "calls.txt"

    def render(jobs, fmt="pdf", output="_site", **env):
        result = subprocess.run(
            ["python3", str(SCRIPT), ".", output, *fmt.split()], cwd=project, capture_output=True, text=True,
            check=False,
            env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "CALLS": str(calls),
                 "PROJECT": str(project), "MEETING": str(meeting), "PER_FILE_JOBS": jobs, **env})
        lines = calls.read_text().splitlines() if calls.exists() else []
        return result, [line.split()[:2] for line in lines]

    return project, render


def test_every_pdf_and_frozen_result_reaches_the_project(site):
    project, render = site
    result, _ = render("3")
    assert result.returncode == 0, result.stdout + result.stderr
    for i in range(5):
        assert (project / "_site" / f"page{i}-handout.pdf").read_text() == "shared"
        assert (project / "_freeze" / f"page{i}" / "execute-results" / "tex.json").is_file()
        assert result.stdout.count(f"Rendered page{i}.qmd --to pdf") == 1


def test_pages_after_the_first_render_at_the_same_time(site):
    _, render = site
    result, calls = render("4", MEET="4")
    assert result.returncode == 0, result.stdout + result.stderr
    # Five renders, so none failed beside the others and ran again alone.
    assert len(calls) == 5


def test_the_first_page_renders_alone_in_the_project(site):
    project, render = site
    _, calls = render("3")
    assert [page for folder, page in calls if folder == str(project)] == ["page0"]
    assert calls[0] == [str(project), "page0"]


def test_files_the_whole_site_shares_are_not_replaced(site):
    project, render = site
    render("3", FAILS="page0")
    assert (project / "_site" / "search.json").read_text() == "whole site"


def test_a_page_that_fails_only_beside_others_renders_again_alone(site):
    project, render = site
    summary = project.parent / "summary.md"
    result, calls = render("3", FAILS_IN_COPY="page2", GITHUB_STEP_SUMMARY=str(summary))
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls[-1] == [str(project), "page2"]
    # The caller's warning check reads this log.
    assert "WARN" not in result.stdout
    assert "1 of 5 pages failed beside others" in result.stdout
    # The reason is kept, so a site whose pages all render twice can be fixed.
    assert "page2.qmd --to pdf failed (exit 1)" in summary.read_text()
    assert "    WARN: side by side" in summary.read_text()
    assert (project / "_site" / "page2-handout.pdf").is_file()


def test_a_page_that_fails_alone_too_fails_the_run_and_shows_why(site):
    _, render = site
    result, _ = render("3", FAILS="page2")
    assert result.returncode == 1
    assert "real error on page2" in result.stdout
    assert "::error::per-file render failed: page2.qmd (pdf)" in result.stdout


def test_the_page_rendered_alone_has_a_pdf(site):
    project, render = site
    result, calls = render("3", fmt="pdf docx", DOCX_ONLY="page0")
    assert result.returncode == 0, result.stdout + result.stderr
    assert [page for folder, page in calls if folder == str(project)] == ["page1"]


@pytest.mark.parametrize("absolute", [False, True])
def test_an_output_directory_outside_the_project(site, absolute):
    project, render = site
    outside = project.parent / "out"
    result, _ = render("3", output=str(outside) if absolute else "../out")
    assert result.returncode == 0, result.stdout + result.stderr
    assert sorted(path.name for path in outside.glob("*.pdf")) == [f"page{i}-handout.pdf" for i in range(5)]


def test_a_read_only_parent_renders_one_page_at_a_time(monkeypatch, capsys):
    sys.path.insert(0, str(SCRIPT.parent))
    from per_file import render_side_by_side as module
    monkeypatch.setattr(module.os, "access", lambda *_: False)
    monkeypatch.setattr(module, "render_page", lambda project, output, rel, formats: (project, rel))
    tasks = [("a.qmd", ["pdf"]), ("b.qmd", ["pdf"])]
    assert list(module.render_side_by_side(".", "_site", tasks, 4)) == [
        ("a.qmd", (".", "a.qmd")), ("b.qmd", (".", "b.qmd"))]
    assert "read-only" in capsys.readouterr().out


def test_one_job_skips_a_redirect_stub_at_its_turn(site):
    project, render = site
    (project / "page1.qmd").write_text("---\nredirect-stub: true\n---\n")
    lines = render("1")[0].stdout.splitlines()
    turns = [line for line in lines if line.startswith(("::group::", "Skipping"))]
    assert [("page0" in line, "page1" in line, "page2" in line) for line in turns[:3]] == [
        (True, False, False), (False, True, False), (False, False, True)]


def test_the_copies_are_deleted(site):
    project, render = site
    # Left by a job that was cancelled.
    (project.parent / ".render-copy-project-old" / "_site").mkdir(parents=True)
    render("3", FAILS="page2")
    assert sorted(path.name for path in project.parent.iterdir()) == ["project", "shared.txt"]


def test_one_job_renders_in_the_project(site):
    project, render = site
    result, calls = render("1")
    assert result.returncode == 0, result.stdout + result.stderr
    assert {folder for folder, _ in calls} == {str(project)}


@pytest.mark.parametrize("jobs", ["0", "-1", "two"])
def test_a_malformed_count_fails(site, jobs):
    result, calls = site[1](jobs)
    assert result.returncode == 1
    assert "PER_FILE_JOBS must be a whole number" in result.stdout
    assert calls == []


def test_html_cannot_render_side_by_side(site):
    result, calls = site[1]("2", fmt="html")
    assert result.returncode == 1
    assert "not html" in result.stdout
    assert calls == []
