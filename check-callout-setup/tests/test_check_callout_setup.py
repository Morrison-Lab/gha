"""Unit tests for check-callout-setup.

The case is a Read box written for rme, which has the shared filter file and
no ``reading:`` entry (gha#3248).
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
SCRIPT = HERE / "check-callout-setup.py"
FILTER = "filters:\n  - coatless-quarto/custom-callout\n"
ENTRY = "custom-callout:\n  reading:\n    title: Read\n"
BOX = "::: {.reading}\nA book.\n:::\n"


@pytest.fixture
def site(tmp_path):
    """Return a function that commits a base, adds files, and runs the check."""

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",  # phi-allow
                        *args], cwd=tmp_path, check=True, capture_output=True)

    def write(files):
        for name, text in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        git("add", "-A")

    def run(base, change, **env):
        git("init", "-q")
        write({"keep.txt": "x", **base})
        git("commit", "-q", "-m", "base")
        write(change)
        settings = {f"CALLOUT_SETUP_{key}": value for key, value in {"BASE_REF": "HEAD", **env}.items()}
        clean = {k: v for k, v in os.environ.items() if k != "GITHUB_EVENT_PATH"}
        return subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, text=True,
                              capture_output=True, env={**clean, **settings}, check=False)

    return run


def test_a_box_with_no_entry_fails(site):
    done = site({"_quarto.yml": FILTER}, {"page.qmd": "Text.\n\n" + BOX})
    assert done.returncode == 1
    assert "::error file=page.qmd,line=3::" in done.stdout
    assert "a `reading:` entry" in done.stdout
    assert "extension under" not in done.stdout


def test_a_box_with_no_extension_fails(site):
    done = site({"_quarto.yml": ENTRY}, {"page.qmd": BOX})
    assert done.returncode == 1
    assert "the custom-callout extension under `filters:`" in done.stdout
    assert "a `reading:` entry" not in done.stdout


@pytest.mark.parametrize("base", [
    {"_quarto.yml": "project:\n  type: website\n", "_quarto-website.yml": FILTER + ENTRY},
    {"_quarto.yml": ENTRY + "filters:\n  - _extensions/coatless-quarto/custom-callout/customcallout.lua\n"},
    {"_quarto.yml": ENTRY + "format:\n  html:\n    filters:\n      - path: custom-callout\n        at: pre-ast\n"},
    {"_quarto.yml": "metadata-files:\n  - box.yml\n", "box.yml": FILTER + ENTRY},
    {"_quarto.yml": "project: {}\n", "chapters/_metadata.yml": FILTER + ENTRY},
    {"_quarto.yml": "project: {}\n", "host.qmd": f"---\n{FILTER}{ENTRY}---\n"},
    {"_quarto.yml": "filters:\n  - lab\n",
     "_extensions/me/lab/_extension.yml": "contributes:\n  filters:\n    - customcallout.lua\n"
     "  metadata:\n    project:\n      custom-callout:\n        reading: {}\n"},
], ids=["profile", "filter path", "format filter", "metadata file", "folder", "front matter", "extension"])
def test_a_box_that_is_set_up_passes(site, base):
    done = site(base, {"_subfiles/_read.qmd": BOX})
    assert done.returncode == 0, done.stdout
    assert "1 callout(s) read; 0 not set up." in done.stdout


def test_an_extension_that_nothing_loads_does_not_count(site):
    done = site({"_quarto.yml": ENTRY,
                 "_extensions/custom-callout/_extension.yml":
                 "contributes:\n  filters:\n    - customcallout.lua\n"}, {"page.qmd": BOX})
    assert done.returncode == 1


@pytest.mark.parametrize("text, line", [
    ("::: reading\nx\n:::\n", 1),
    (":::: {#read-x .column .reading collapse=\"false\"}\nx\n::::\n", 1),
    ("```\n::: {.reading}\n```\n\n::: {.reading}\nx\n:::\n", 5),
])
def test_each_form_of_the_box_is_read(site, text, line):
    done = site({"_quarto.yml": "project: {}\n"}, {"page.qmd": text})
    assert done.stdout.count("::error") == 1
    assert f"line={line}::" in done.stdout


@pytest.mark.parametrize("text", [
    "```\n::: {.reading}\n```\n",
    "<!--\n::: {.reading}\n:::\n-->\n",
    "::: {.callout-note}\nx\n:::\n",
    "::: {.reading-list}\nx\n:::\n",
    "::: {.column width=\"1.reading\"}\nx\n:::\n",
])
def test_other_text_is_not_a_box(site, text):
    done = site({"_quarto.yml": "project: {}\n"}, {"page.qmd": text})
    assert done.returncode == 0, done.stdout


def test_an_old_box_is_not_read(site):
    done = site({"_quarto.yml": "project: {}\n", "page.qmd": BOX}, {"page.qmd": BOX + "\nMore.\n"})
    assert done.returncode == 0
    assert "0 callout(s) read" in done.stdout


def test_the_whole_tree_holds_the_old_box(site):
    done = site({"_quarto.yml": "project: {}\n", "page.qmd": BOX}, {}, WHOLE_TREE="true")
    assert done.returncode == 1


def test_a_class_can_need_one_more_filter(site):
    base = {"_quarto.yml": FILTER + ENTRY}
    done = site(base, {"page.qmd": BOX}, CLASSES="reading:watch-callouts.lua")
    assert done.returncode == 1
    assert "lacks watch-callouts.lua under `filters:`" in done.stdout


@pytest.mark.parametrize("env", [
    {"FAIL": "false"}, {"PATHS_IGNORE": "page.qmd"}, {"GLOBS": "other/*.qmd"},
    {"CLASSES": "videos"}, {"BASE_REF": ""}, {"BASE_REF": "no-such-ref"},
], ids=lambda env: "=".join(*env.items()))
def test_settings_that_let_the_box_pass(site, env):
    done = site({"_quarto.yml": "project: {}\n"}, {"page.qmd": BOX}, **env)
    assert done.returncode == 0, done.stdout


def test_a_repository_with_no_quarto_project_is_skipped(site):
    done = site({"_metadata.yml": "x: 1\n"}, {"page.qmd": BOX})
    assert done.returncode == 0
    assert "no _quarto*.yml" in done.stdout


def test_a_file_that_is_not_yaml_is_passed_over(site):
    done = site({"_quarto.yml": FILTER + ENTRY, "bad.qmd": "---\nfilters:\n  - a: b: c\n---\n"},
                {"page.qmd": BOX})
    assert done.returncode == 0, done.stderr
    assert "Not read, since it is not valid YAML: bad.qmd" in done.stdout
