"""Tests for check-python-files.py; they need Ruff."""

import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

DIR = Path(__file__).resolve().parents[1]
SCRIPT = DIR / "check-python-files.py"
WORKFLOWS = DIR.parent / ".github" / "workflows"
CLEAN = '"""A module."""\n\nx = 1\n'
BAD = CLEAN + "if x == None:\n    pass\n"
# Python that only a page's script may hold: no docstring, a name from the
# page, a late import, and a semicolon that hides a value.
PAGE_SCRIPT = "def area(r):\n    return r\n\n\nimport math\n\nshown;\nshown\n"


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",  # phi-allow
                    *args], check=True, capture_output=True)


def write(repo, text, name="tool.py"):
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    write(tmp_path, "x\n", "README.md")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def run(repo, **settings):
    """The exit status and output of the check, with settings by short name."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON_FILES_")}
    env.update({f"PYTHON_FILES_{k}": v for k, v in settings.items()})
    done = subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env=env,
                          capture_output=True, text=True, check=False)
    assert "Traceback" not in done.stderr, done.stderr
    return done.returncode, done.stdout


def rules(output):
    """Each finding as (path, line, rule)."""
    return [(path, int(line), rule) for path, line, rule in
            re.findall(r"file=(.*),line=(\d+)::([A-Za-z-]+\d*)", output)]


def test_an_added_line_that_breaks_a_rule_fails(repo):
    write(repo, BAD)
    write(repo, "if x == None: pass\n", "notes.txt")
    code, out = run(repo, BASE_REF="HEAD")
    assert code == 1
    assert "::error file=tool.py,line=4::E711" in out
    assert {path for path, _, _ in rules(out)} == {"tool.py"}


def test_a_clean_file_passes(repo):
    write(repo, CLEAN)
    code, out = run(repo, BASE_REF="HEAD")
    assert code == 0 and "Linted 1 Python file(s)" in out


def test_only_added_lines_are_reported(repo):
    write(repo, BAD, "\u00e9t\u00e9 two.py")
    git(repo, "commit", "-qm", "old")
    write(repo, BAD + "f = lambda: 1\n", "\u00e9t\u00e9 two.py")
    assert rules(run(repo, BASE_REF="HEAD")[1]) == [("\u00e9t\u00e9 two.py", 6, "E731")]
    assert len(rules(run(repo, WHOLE_TREE="true")[1])) > 1


def test_a_changed_call_that_looks_like_a_link_is_judged(repo):
    old = CLEAN + 'h = {"k": print}\nh["k"](x)\n'
    write(repo, old)
    git(repo, "commit", "-qm", "old")
    write(repo, old.replace("](x)", "](x==None)"))
    assert "E711" in run(repo, BASE_REF="HEAD")[1]


def test_a_moved_file_is_not_new(repo):
    write(repo, BAD)
    git(repo, "commit", "-qm", "old")
    git(repo, "mv", "tool.py", "moved.py")
    assert run(repo, BASE_REF="HEAD")[0] == 0


def test_a_line_that_lost_its_indent_is_judged(repo):
    text = '"""A module."""\n\n\ndef f(x):\n    """Return x."""\n    return x\n'
    write(repo, text)
    git(repo, "commit", "-qm", "old")
    write(repo, text.replace("    return x", "return x"))
    assert (("tool.py", 6, "F706")) in rules(run(repo, BASE_REF="HEAD")[1])


def test_an_added_import_is_judged_with_its_block(repo):
    old = '"""A module."""\n\nimport os\nimport sys\n\nprint(os, sys)\n'
    write(repo, old)
    git(repo, "commit", "-qm", "old")
    # Ruff reports I001 at line 3, which the change did not add.
    write(repo, old.replace("sys\n\n", "sys\nimport json\n\n").replace("(os", "(json, os"))
    assert ("tool.py", 3, "I001") in rules(run(repo, BASE_REF="HEAD")[1])


def test_an_old_unsorted_block_is_not_reported(repo):
    old = '"""A module."""\n\nimport sys\nimport os\n\nprint(os, sys)\n'
    write(repo, old)
    git(repo, "commit", "-qm", "old")
    write(repo, old + "print(1)\n")
    assert run(repo, BASE_REF="HEAD")[0] == 0


def test_a_long_finding_is_reported_only_at_its_first_line(repo):
    old = CLEAN + "if x:\n    y = 1\nelse:\n    y = 2\n"
    write(repo, old)
    git(repo, "commit", "-qm", "old")
    # SIM108 spans the whole statement, and only its last line is new.
    write(repo, old.replace("y = 2", "y = 3"))
    assert run(repo, BASE_REF="HEAD")[0] == 0
    assert "SIM108" in run(repo, WHOLE_TREE="true")[1]


def test_a_page_script_gets_the_chunk_rules(repo):
    write(repo, PAGE_SCRIPT, "chapters/_subfiles/a.py")
    assert run(repo, BASE_REF="HEAD")[0] == 0
    found = {rule for _, _, rule in rules(run(repo, BASE_REF="HEAD", PAGE_SCRIPTS="")[1])}
    assert {"D103", "E402", "E703", "F821", "F401", "B018"} <= found
    write(repo, "if shown == None:\n    pass\n", "chapters/_subfiles/b.py")
    assert rules(run(repo, BASE_REF="HEAD")[1]) == [("chapters/_subfiles/b.py", 1, "E711")]


def manifest_for(text):
    """A sync manifest that says synced.py should hold the text."""
    entry = {"path": "synced.py", "source_path": "synced.py", "commit": "c", "source_url": "u",
             "sha256": hashlib.sha256(text.encode()).hexdigest()}
    return json.dumps({"files": [entry]})


@pytest.mark.parametrize("text, code", [(BAD, 0), (BAD + "x = 2\n", 1)],
                         ids=["as synced", "edited here"])
def test_a_synced_copy_is_passed_over(repo, text, code):
    write(repo, text, "synced.py")
    write(repo, manifest_for(BAD), ".github/site-scaffolding.json")
    git(repo, "commit", "-qm", "sync")
    assert run(repo, BASE_REF="HEAD~1")[0] == code


def test_noqa_and_the_repository_configuration_work(repo):
    write(repo, BAD.replace("None:", "None:  # noqa: E711 -- compares an array"))
    assert run(repo, BASE_REF="HEAD")[0] == 0
    write(repo, 'exclude = ["kept/**"]\n[lint]\nselect = ["E731"]\n', "ruff.toml")
    write(repo, BAD + "f = lambda: 1\n")
    write(repo, "f = lambda: 1\n", "kept/a.py")
    assert rules(run(repo, BASE_REF="HEAD")[1]) == [("tool.py", 6, "E731")]


@pytest.mark.parametrize("name", ["tools/test_a.py", "tests/helper.py", "tools/tests/helper.py"])
def test_a_test_file_needs_no_docstring(repo, name):
    write(repo, "def test_a():\n    assert True\n", name)
    assert run(repo, BASE_REF="HEAD")[0] == 0


@pytest.mark.parametrize("setting", [
    {"FAIL": "false"}, {"PATHS_IGNORE": "tool.py"}, {"GLOBS": "other/*.py"},
    {"BASE_REF": ""}, {"BASE_REF": "no-such-ref"},
], ids=lambda setting: "=".join(*setting.items()))
def test_a_setting_that_lets_the_line_pass(repo, setting):
    write(repo, BAD)
    code, out = run(repo, **{"BASE_REF": "HEAD", **setting})
    assert code == 0, out
    assert ("::warning file=tool.py,line=4::E711" in out) == ("FAIL" in setting)
    assert ("Skipping" in out) == ("BASE_REF" in setting)


@pytest.mark.parametrize("config, message", [
    ("missing.toml", "'missing.toml' not found"), ("broken.toml", "Ruff failed"),
])
def test_a_bad_configuration_stops_the_check(repo, config, message):
    write(repo, "line-length = [\n", "broken.toml")
    write(repo, BAD)
    code, out = run(repo, BASE_REF="HEAD", FAIL="false", CONFIG=config)
    assert code == 2 and message in out


def test_a_missing_configuration_stops_a_run_with_no_base(repo):
    assert run(repo, BASE_REF="", CONFIG="missing.toml")[0] == 2


def test_a_file_missing_from_the_checkout_is_skipped(repo):
    write(repo, BAD)
    (repo / "tool.py").unlink()
    assert run(repo, WHOLE_TREE="true")[0] == 0


def test_the_action_the_workflow_and_the_script_agree():
    if (WORKFLOWS / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = yaml.safe_load((DIR / "action.yml").read_text(encoding="utf-8"))
    # YAML 1.1 reads the key `on` as true.
    workflow = yaml.safe_load((WORKFLOWS / "check-python-files.yml").read_text(encoding="utf-8"))[True]
    of_action = {name: spec["default"] for name, spec in action["inputs"].items()}
    of_workflow = {name: spec["default"] for name, spec in workflow["workflow_call"]["inputs"].items()}
    assert set(of_action) - {"base-ref"} == set(of_workflow) - {"runs-on"}
    for name in set(of_action) & set(of_workflow):
        value = of_workflow[name]
        assert of_action[name] == (str(value).lower() if isinstance(value, bool) else value), name
    script = runpy.run_path(str(SCRIPT))
    assert script["DEFAULT_GLOBS"] == of_workflow["globs"]
    assert script["DEFAULT_PAGE_SCRIPTS"] == of_workflow["page-scripts"]
    assert script["rufflint"].DEFAULT_CONFIG == of_workflow["config"]
    assert script["_DEFAULT_FAIL"] == of_workflow["fail"]
