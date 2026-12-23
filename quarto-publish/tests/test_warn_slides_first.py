"""A page whose slides would hide its html's code is named (gha#2621).

The formats, their order, and each `echo` and `freeze` are what `quarto inspect`
printed for the same pages with Quarto 1.8.25, where a real render lost the code
of the first group only.
"""

import json
import os
import pathlib
import stat
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "quarto-publish"))

from per_file.html_loses_code import html_loses_code  # noqa: E402
from per_file.slides_before_html import slides_before_html  # noqa: E402

SCRIPT = ROOT / "quarto-publish" / "per_file" / "warn_slides_first.py"
SLIDES = {"execute": {"echo": False, "freeze": "auto"}}
SHOWN = {"execute": {"echo": True, "freeze": "auto"}}


def info(*formats, engine="jupyter"):
    return {"engines": [engine], "formats": dict(formats)}


@pytest.mark.parametrize("page", [
    info(("revealjs", SLIDES), ("html", SHOWN)),
    info(("revealjs", SLIDES), ("docx", SHOWN), ("html", SHOWN)),
    info(("revealjs", SLIDES), ("html", SHOWN), engine="knitr"),
    info(("acm-revealjs", SLIDES), ("acm-html", SHOWN)),
])
def test_the_html_page_loses_its_code(page):
    assert html_loses_code(page) == next(iter(page["formats"]))


@pytest.mark.parametrize("page", [
    info(("html", SHOWN), ("revealjs", SLIDES)),
    info(("revealjs", SLIDES)),
    info(("revealjs", SHOWN), ("html", SHOWN)),
    info(("revealjs", SLIDES), ("html", SLIDES)),
    info(("revealjs", {"execute": {"echo": False, "freeze": False}}), ("html", SHOWN)),
    info(("revealjs", SLIDES), ("html", SHOWN), engine="markdown"),
    {},
])
def test_the_html_page_keeps_its_code(page):
    assert html_loses_code(page) is None


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_which_pages_are_worth_an_inspect(tmp_path):
    first = "---\nformat:\n  revealjs: default\n  html: default\n---\n"
    write(tmp_path / "a.qmd", first)
    write(tmp_path / "b.qmd", "---\nformat:\n  html: default\n  revealjs: default\n---\n")
    write(tmp_path / "c.qmd", "# No front matter\n")
    write(tmp_path / "d.qmd", "---\nformat: [revealjs, html]\n---\n")
    write(tmp_path / "e.qmd", "---\nformat: {\n---\n")
    write(tmp_path / "sub" / "_metadata.yml", "format:\n  revealjs: default\n")
    write(tmp_path / "sub" / "f.qmd", "---\nformat:\n  html: default\n---\n")
    write(tmp_path / "sub" / "g.qmd", "---\ntitle: G\n---\n")
    names = ["a.qmd", "b.qmd", "c.qmd", "d.qmd", "e.qmd", "sub/f.qmd", "sub/g.qmd"]
    assert [n for n in names if slides_before_html(tmp_path, n)] == ["a.qmd", "d.qmd", "sub/f.qmd"]


STUB_QUARTO = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["CALLS"], "a") as calls:
    calls.write(" ".join(sys.argv[1:]) + " " + os.environ.get("QUARTO_PROFILE", "") + "\\n")
if sys.argv[1:] == ["inspect", "."]:
    print(json.dumps({"files": {"input": [os.path.abspath(p) for p in os.environ["INPUTS"].split()]}}))
elif sys.argv[1] == "inspect":
    print(os.environ["INFO"])
"""


def run(tmp_path, command, inputs="a.qmd", **env):
    """Run COMMAND with a stub quarto; return the result and quarto's calls."""
    quarto = tmp_path / "bin" / "quarto"
    write(quarto, STUB_QUARTO)
    quarto.chmod(quarto.stat().st_mode | stat.S_IXUSR)
    calls = tmp_path / "bin" / "calls"
    write(calls, "")
    project = tmp_path / "site"
    write(project / "_quarto.yml", "project:\n  type: website\n")
    result = subprocess.run(command, cwd=project, capture_output=True, text=True, check=False, env={
        **os.environ, "PATH": f"{quarto.parent}{os.pathsep}{os.environ['PATH']}",
        "CALLS": str(calls), "INPUTS": inputs,
        "INFO": json.dumps(info(("revealjs", SLIDES), ("html", SHOWN))), **env})
    return result, calls.read_text(encoding="utf-8").splitlines()


FIRST = "---\nformat:\n  revealjs: default\n  html: default\n---\n"


def test_the_page_is_named_and_the_run_passes(tmp_path):
    write(tmp_path / "site" / "a.qmd", FIRST)
    write(tmp_path / "site" / "not-rendered.qmd", FIRST)
    result, calls = run(tmp_path, [sys.executable, str(SCRIPT), "."])
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("::warning file=a.qmd,line=1::") == 1
    assert "not-rendered" not in result.stdout
    assert [c.split()[:2] for c in calls] == [["inspect", "."], ["inspect", "a.qmd"]]


def test_a_page_that_cannot_be_read_hides_no_other(tmp_path):
    write(tmp_path / "site" / "a.qmd", FIRST.replace("format:", "date: 2026-02-30\nformat:"))
    (tmp_path / "site" / "b.qmd").symlink_to("gone.qmd")
    result, _ = run(tmp_path, [sys.executable, str(SCRIPT), "."])
    assert result.returncode == 0, result.stderr
    assert "::warning file=a.qmd,line=1::" in result.stdout


def test_an_unexpected_error_does_not_stop_the_render(tmp_path):
    write(tmp_path / "site" / "a.qmd", FIRST)
    write(tmp_path / "site" / "_metadata.yml", "date: 2026-02-30\n")
    result, _ = run(tmp_path, [sys.executable, str(SCRIPT), "."])
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("Stopped looking")
    result, _ = run(tmp_path, [sys.executable, str(SCRIPT), "."], INFO="not json")
    assert result.returncode == 0, result.stderr


def test_a_site_with_no_such_page_runs_no_inspect(tmp_path):
    write(tmp_path / "site" / "a.qmd", "---\ntitle: A\n---\n")
    result, calls = run(tmp_path, [sys.executable, str(SCRIPT), "."])
    assert (result.returncode, result.stdout, calls) == (0, "", [])


@pytest.mark.parametrize("script, formats, warned", [
    ("quarto-publish", "", True),
    ("quarto-publish", "html", False),
    ("preview", "default", True),
    ("preview", "html", False),
])
def test_only_a_render_that_names_no_format_looks(tmp_path, script, formats, warned):
    write(tmp_path / "site" / "a.qmd", FIRST)
    result, calls = run(
        tmp_path, ["bash", str(ROOT / script / "render-site.sh")], PROJECT_PATH=".", OUTPUT_DIR="_site",
        FORMATS=formats, PER_FILE_FORMATS="", RENDER_PROFILE="website", SETUP_JULIA="false",
        PER_FILE_SCRIPT=str(ROOT / "quarto-publish" / "render-per-file.py"),
        REDIRECT_STUBS_SCRIPT=str(ROOT / "quarto-publish" / "redirect-stubs.py"),
        FAIL_ON_WARN="true", SKIP_DOCX="true", DOCX_TRACKED_CHANGES="false", TINYTEX="false",
        HAS_LABEL_PDF="false", HAS_LABEL_DOCX="false", HAS_LABEL_REVEALJS="false")
    assert result.returncode == 0, result.stdout + result.stderr
    assert ("::warning file=a.qmd,line=1::" in result.stdout) is warned
    assert ("inspect a.qmd website" in calls) is warned
