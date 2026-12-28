"""The orphan rule: a subfile that no page includes (gha#2404)."""

import os
import pathlib
import subprocess
import sys
import time

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "check-submodule-includes.py"
INC = "{{< include %s >}}\n"


def git(repo, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@example.org"]  # phi-allow
    subprocess.run(["git", "-C", str(repo), *who, *args], check=True, capture_output=True)


def commit(repo, files, message="x"):
    for name, text in files.items():
        path = repo / name
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, {
        "chapters/a.qmd": INC % "_subfiles/_a.qmd",
        "chapters/_subfiles/_a.qmd": "A.\n" + INC % "_subfiles/deep/_b.qmd",
        "chapters/_subfiles/deep/_b.qmd": "B.\n",
        "chapters/_subfiles/_old.qmd": "Old.\n",
    })
    git(tmp_path, "checkout", "-qb", "pr")
    return tmp_path


def run(repo, **env):
    result = subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, capture_output=True, text=True,
                            check=False, env={**os.environ, "CSI_BASE_REF": "main", "CSI_ORPHANS": "true", **env})
    assert result.returncode == 0, result.stdout + result.stderr
    return sorted(line.split("file=")[1].split(",")[0] for line in result.stdout.split("\n")
                  if line.startswith("::warning file="))


def test_whole_tree_lists_every_orphan(repo):
    assert run(repo, CSI_WHOLE_TREE="true") == ["chapters/_subfiles/_old.qmd"]


def test_the_rule_can_be_turned_off(repo):
    assert run(repo, CSI_WHOLE_TREE="true", CSI_ORPHANS="false") == []


def test_the_rule_is_on_by_default(repo):
    assert run(repo, CSI_WHOLE_TREE="true", CSI_ORPHANS="") == ["chapters/_subfiles/_old.qmd"]


@pytest.mark.parametrize("name", ["_subfiles/outtakes/_c.qmd", "_subfiles/_OUTTAKES-c.qmd"])
def test_an_outtake_is_kept_on_purpose(repo, name):
    commit(repo, {name: "C.\n"})
    assert run(repo) == []


def test_an_old_orphan_the_diff_leaves_alone_is_not_reported(repo):
    commit(repo, {"chapters/a.qmd": "New text.\n" + INC % "_subfiles/_a.qmd"})
    assert run(repo) == []


def test_an_edited_or_added_orphan_is_reported(repo):
    commit(repo, {"chapters/_subfiles/_old.qmd": "Old, edited.\n", "chapters/_subfiles/_new.qmd": "New.\n"})
    assert run(repo) == ["chapters/_subfiles/_new.qmd", "chapters/_subfiles/_old.qmd"]


def test_an_orphan_whose_include_goes_away_is_reported(repo):
    commit(repo, {"chapters/a.qmd": "Moved to another site.\n"})
    assert run(repo) == ["chapters/_subfiles/_a.qmd"]


def test_a_deleted_page_leaves_its_subfile_behind(repo):
    commit(repo, {"chapters/a.qmd": None})
    assert run(repo) == ["chapters/_subfiles/_a.qmd"]


def test_a_subfile_deleted_with_its_page_is_not_reported(repo):
    commit(repo, {"chapters/a.qmd": None, "chapters/_subfiles/_a.qmd": None, "chapters/_subfiles/deep/_b.qmd": None})
    assert run(repo) == []


def test_two_subfiles_that_only_include_each_other_are_orphans(repo):
    commit(repo, {"_subfiles/_x.qmd": INC % "_y.qmd", "_subfiles/_y.qmd": INC % "_x.qmd"})
    assert run(repo) == ["_subfiles/_x.qmd", "_subfiles/_y.qmd"]


@pytest.mark.parametrize("name, text", [
    ("b.qmd", '```{r}\nknitr::knit_child("_subfiles/_x.qmd")\n```\n'),
    ("b.qmd", "```{r child='_subfiles/_x.qmd'}\n```\n"),
    ("b.qmd", INC % '"_subfiles/_x.qmd"'),
    ("nb.ipynb", '{"cells": [{"source": ["{{< include _subfiles/_x.qmd >}}"]}]}'),
    ("_quarto.yml", "website:\n  sidebar:\n    - _subfiles/_x.qmd\n"),
    ("build.R", "files <- c('_subfiles/_x.qmd')\n"),
])
def test_a_subfile_named_another_way_counts_as_shown(repo, name, text):
    commit(repo, {"_subfiles/_x.qmd": "X.\n", name: text})
    assert run(repo) == []


def test_a_subfile_the_text_only_mentions_is_an_orphan(repo):
    commit(repo, {"_subfiles/_x.qmd": "X.\n", "README.md": "See `_subfiles/_x.qmd`.\n",
                  "_draft.qmd": INC % "_subfiles/_x.qmd"})
    assert run(repo) == ["_subfiles/_x.qmd"]


def test_the_allow_comment_needs_a_reason(repo):
    pragma = "<!-- check-submodule-includes: allow-orphan:%s -->\nX.\n"
    commit(repo, {"_subfiles/_x.qmd": pragma % " mds includes it", "_subfiles/_y.qmd": pragma % ""})
    assert run(repo) == ["_subfiles/_y.qmd"]


def test_an_ignored_path_is_not_reported(repo):
    commit(repo, {"_subfiles/_x.qmd": "X.\n"})
    assert run(repo, CSI_PATHS_IGNORE="_subfiles/**") == []


def test_a_long_unbroken_run_in_a_script_takes_linear_time(repo):
    commit(repo, {"_subfiles/_x.qmd": "X.\n", "a.js": "const icon = 'data:image/png;base64," + "A" * 400_000 + "'\n"})
    start = time.monotonic()
    assert len(run(repo)) == 1
    assert time.monotonic() - start < 20
