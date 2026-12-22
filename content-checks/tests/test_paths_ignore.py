"""A caller's shared paths-ignore reaches every bundled check (gha#2502)."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "run-content-checks.py"
spec = importlib.util.spec_from_file_location("rcc_ignore", SCRIPT)
rcc = importlib.util.module_from_spec(spec)
sys.modules["rcc_ignore"] = rcc
spec.loader.exec_module(rcc)

SENTENCE = "The old page explained how the spread of the data changes the fit.\n"

# One page per check that gained the input, each with a finding of that check.
BAD_PAGES = {
    "check-bare-yes-no": "::: {#sol-a}\n\nYes.\n\n:::\n",
    "check-base-r-tabs": ("::: {.panel-tabset}\n\n#### R (tidymodels)\n\n"
                          "```{r}\nfit(x)\n```\n\n#### Python\n\n"
                          "```{python}\nfit(x)\n```\n\n:::\n"),
    "check-code-fold": "```{r}\n#| code-fold: false\n#| label: fig-a\nplot(1)\n```\n",
    "check-code-messages": "```{r}\nggplot(d) + geom_smooth()\n```\n",
    "check-def-title-synonyms": ("::: {#def-a}\n\n#### Mean (also called average)\n\n"
                                 "The mean is a number.\n\n:::\n"),
    "check-def-wiktionary": "::: {#def-b}\n\n#### Kernel\n\nA **kernel** is a map.\n\n:::\n",
    "check-exercise-background": ("::: {#def-kernel}\n#### Kernel\nA kernel is a map.\n:::\n\n"
                                  "::: {#exr-a}\n#### Maximize the kernel\n\n"
                                  "Find the maximum.\n:::\n"),
    "check-exercise-ends-with-task": ("::: {#exr-b}\n\nWhat is the slope?\n\n"
                                      "![A line](a.svg)\n\n:::\n"),
    "check-exercise-question-paragraph": (
        "::: {#exr-c}\n\nA study follows 100 patients for a year and records each death. "
        "Compute the death rate.\n\n:::\n"),
    "check-key-equations-displayed": (
        "::: {#thm-a}\n\n#### The mean minimizes the loss\n\n$$a = b + c$$\n\n:::\n\n"
        "::: {.proof}\n\nBy algebra, $a = b + c$.\n\n:::\n"),
    "check-removed-content": "",
}


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t",
                    "-c", "user.email=t@t", *args], check=True, capture_output=True)


def run(repo, monkeypatch, name):
    monkeypatch.chdir(repo)
    # The cache keeps check-def-wiktionary off the network.
    cache = repo / "cache.json"
    cache.write_text(json.dumps({"kernel": True}))
    monkeypatch.setenv("DWK_CACHE", str(cache))
    return rcc.main(["--base-ref", "HEAD~1", "--only", name])


@pytest.mark.parametrize("name", sorted(BAD_PAGES))
def test_shared_paths_ignore_reaches_the_check(tmp_path, monkeypatch, name):
    page = tmp_path / "reports" / "page.qmd"
    page.parent.mkdir()
    page.write_text("Intro.\n\n" + SENTENCE)
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    page.write_text("Intro.\n\n" + BAD_PAGES[name])
    git(tmp_path, "commit", "-qam", "edit")
    config = tmp_path / ".github" / "content-checks.yml"
    config.parent.mkdir()
    fail = f"checks:\n  {name}:\n    fail: 'true'\n"  # some only warn by default
    config.write_text(fail)
    assert run(tmp_path, monkeypatch, name) == 1

    config.write_text("defaults:\n  paths-ignore: 'reports'\n" + fail)
    assert run(tmp_path, monkeypatch, name) == 0


def test_every_bundled_check_takes_paths_ignore():
    lacking = [n for n, c in rcc.discover().items() if "paths-ignore" not in c.env_inputs.values()]
    assert lacking == []
