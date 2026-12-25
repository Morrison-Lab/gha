"""Tests for check-errata-label. Run: python3 -m pytest check-errata-label/tests/ -q"""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-errata-label.py"
spec = importlib.util.spec_from_file_location("check_errata_label", SCRIPT)
cel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cel)

FIX = "Errata: [Sets](https://morrison-lab.github.io/mcs/chapters/sets.html): the sign was wrong."
NONE = "Errata: none: a reworded explanation"
CODE = "```{python}\ntotal = 0\nfor x in xs:\n    total += x\n    print(total)\n```\n"
PAGE = "---\ntitle: Sets\n---\n\nA set has [members](a.qmd).\nIt has no order,\nand no repeats.\n\nThe empty set has none.\n\n" + CODE + "\n{{< include _sub.qmd >}}\n"


def git(repo, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],  # phi-allow
                          cwd=repo, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    write(tmp_path, "chapters/sets.qmd", PAGE)
    write(tmp_path, "README.md", "Read me.\n")
    write(tmp_path, "chapters/_sub.qmd", "A wrong claim.\n")
    write(tmp_path, "chapters/_right.qmd", "A right claim.\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def write(repo, name, text):
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)


def run(repo, body="", labels=(), **env):
    git(repo, "add", "-A")
    base = {k: v for k, v in os.environ.items() if k not in ("PR_BODY_TOKEN", "CONTENT_CHECKS_BUNDLE")}
    done = subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, capture_output=True, text=True, check=False,
                          env={**base, "ERRL_BASE_REF": "HEAD", "ERRL_PR_BODY": body,
                               "ERRL_PR_LABELS": json.dumps(list(labels)), **env})
    return done.returncode, done.stdout + done.stderr


def edit(repo):
    write(repo, "chapters/sets.qmd", PAGE.replace("no order", "an order"))


@pytest.mark.parametrize("body, labels, code, message", [
    ("Fixes a sign.", [], 1, "edits published pages (chapters/sets.qmd)"),
    (f"Fixes a sign.\n\n{FIX}\n", ["errata"], 0, "lists 1 correction(s)"),
    (f"{FIX}\r\n  {FIX}  \r\n", ["Errata"], 0, "lists 2 correction(s)"),
    (f"{FIX} <!-- checked -->", ["errata"], 0, "lists 1 correction(s)"),
    (FIX, [], 1, "has no 'errata' label"),
    ("Fixes a sign.", ["errata"], 1, "lists no correction"),
    (NONE, [], 0, "lists 0 correction(s)"),
    ("**Errata**: none: reworded", [], 0, "lists 0 correction(s)"),
    ("Errata: none (an added example)", [], 0, ""),
    (NONE, ["errata"], 1, "lists no correction"),
    (f"{FIX}\n{NONE}", ["errata"], 1, "both lists a correction and says"),
    ("Errata: none", [], 1, "Cannot read this line"),
    ("Errata: none.", [], 1, "Cannot read this line"),
    ("Errata: the sign was wrong", ["errata"], 1, "Cannot read this line"),
    ("Errata: [Sets](https://<site>/<page>.html): what changed.", ["errata"], 1, "Cannot read this line"),
    # Forms that csci201's tools/errata.py rejects (gha#2860).
    (f"- {FIX}", ["errata"], 1, "Cannot read this line of the description: '- Errata: [Sets]"),
    (f"**Errata:** {FIX[8:]}", ["errata"], 1, "Cannot read this line"),
    (f"errata: {FIX[8:]}", ["errata"], 1, "Cannot read this line"),
    (f"<!-- a note --> {FIX}", ["errata"], 1, "Cannot read this line"),
    ("Errata: [Sets](https://example.org/sets.html): the sign was wrong.", ["errata"], 1, "Cannot read this line"),
    (FIX.replace("https", "http"), ["errata"], 1, "Cannot read this line"),
    (FIX.replace("[Sets]", "[Sets [1]]"), ["errata"], 1, "Cannot read this line"),
    (FIX.replace(" the sign was wrong.", ""), ["errata"], 1, "Cannot read this line"),
    (f"{FIX}\nx\u2028Errata: junk", ["errata"], 1, "Cannot read this line"),
    # It reads a comment or a code block too, but not a line that opens one.
    (f"{FIX}\n<!--\nErrata: [Page](url): what changed.\n-->", ["errata"], 1, "in a comment or a code block"),
    (f"{FIX}\n```\n{FIX}\n```", ["errata"], 1, "in a comment or a code block"),
    (f"{FIX}\n<!-- Errata: an example -->", ["errata"], 0, "lists 1 correction(s)"),
    # An example in a template's comment, or in a code block, says nothing.
    (f"<!-- {FIX} -->\n<!--\n{NONE}\n-->", [], 1, "edits published pages"),
    (f"```\n{NONE}\n```", [], 1, "edits published pages"),
])
def test_the_label_and_the_line_go_together(repo, body, labels, code, message):
    edit(repo)
    got, out = run(repo, body, labels)
    assert got == code and message in out, out


@pytest.mark.parametrize("name, text", [
    ("README.md", "Read me first.\n"),
    ("chapters/new.qmd", "A new page.\n"),
    ("chapters/sets.qmd", PAGE.replace("(a.qmd)", "(b.qmd)")),
    ("chapters/sets.qmd", PAGE.replace("order,\nand", "order, and")),
    ("chapters/sets.qmd", PAGE.replace("has [members](a.qmd).\nIt has", "has [members](a.qmd). It\nhas")),
    ("chapters/sets.qmd", PAGE.replace("The empty", "<!-- a note\n\nover lines -->\n\nThe empty")),
    ("chapters/sets.qmd", PAGE.replace("The empty", "{{< slidebreak >}}\n\nThe empty")),
    ("chapters/sets.qmd", None),
])
def test_what_is_not_an_edit(repo, name, text):
    if text is None:
        (repo / name).unlink()
    else:
        write(repo, name, text)
    code, out = run(repo)
    assert code == 0 and "edits 0 published page(s)" in out, out


def test_a_link_whose_text_wraps_is_not_an_edit(repo):
    write(repo, "chapters/sets.qmd", "See [the long link text](a.qmd) here.\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "link")
    write(repo, "chapters/sets.qmd", "See [the long\nlink text](a.qmd) here.\n")
    assert run(repo)[0] == 0


@pytest.mark.parametrize("old, new", [
    ("    print(total)", "print(total)"),
    ("    total += x\n    print(total)\n", "    print(total)\n    total += x\n"),
    ("include _sub.qmd", "include _right.qmd"),
    ("\n{{< include _sub.qmd >}}\n", ""),
    ("title: Sets", "title: Families"),
    ("It has no order,\n", ""),
])
def test_a_small_fix_is_an_edit(repo, old, new):
    assert PAGE.count(old) == 1
    write(repo, "chapters/sets.qmd", PAGE.replace(old, new))
    code, out = run(repo)
    assert code == 1 and "edits published pages (chapters/sets.qmd)" in out, out


def test_a_removed_or_a_new_subfile_is_an_edit(repo):
    write(repo, "chapters/sets.qmd", PAGE.replace("\n{{< include _sub.qmd >}}\n", ""))
    (repo / "chapters/_sub.qmd").unlink()
    assert "edits published pages (chapters/_sub.qmd)" in run(repo)[1]
    write(repo, "chapters/sets.qmd", PAGE + "\n{{< include _more.qmd >}}\n")
    write(repo, "chapters/_sub.qmd", "A wrong claim.\n")
    write(repo, "chapters/_more.qmd", "Another claim.\n")
    assert "edits published pages (chapters/_more.qmd)" in run(repo)[1]


def test_a_renamed_subfile_is_not_an_edit(repo):
    git(repo, "mv", "chapters/_sub.qmd", "chapters/_claim.qmd")
    write(repo, "chapters/sets.qmd", PAGE.replace("_sub", "_claim"))
    code, out = run(repo)
    assert code == 0, out


def test_text_that_moves_to_a_subfile_is_not_an_edit(repo):
    kept, moved = PAGE[:PAGE.index("The empty")], PAGE[PAGE.index("The empty"):PAGE.index("\n{{<")]
    write(repo, "chapters/sets.qmd", kept + "{{< include _subfiles/_empty.qmd >}}\n\n{{< include _sub.qmd >}}\n")
    write(repo, "chapters/_subfiles/_empty.qmd", moved)
    assert run(repo)[0] == 0
    # The same move with a changed word is one.
    write(repo, "chapters/_subfiles/_empty.qmd", moved.replace("none", "one"))
    assert run(repo)[0] == 1


def test_the_label_needs_a_line_whatever_the_pr_changes(repo):
    write(repo, "README.md", "Read me first.\n")
    assert run(repo, "", ["errata"])[0] == 1
    assert run(repo, FIX, ["errata"])[0] == 0


def test_the_inputs(repo):
    edit(repo)
    assert run(repo, ERRL_CONTENT_PATHS="notes/**")[0] == 0
    assert run(repo, ERRL_PATHS_IGNORE="chapters/**")[0] == 0
    assert run(repo, FIX, ["fix"], ERRL_LABEL="fix")[0] == 0
    code, out = run(repo, ERRL_FAIL="false")
    assert code == 0 and "::warning title=Errata" in out


def test_it_skips(repo):
    edit(repo)
    code, out = run(repo, ERRL_BASE_REF="")
    assert code == 0 and "Skipping" in out and "::" not in out
    code, out = run(repo, ERRL_BASE_REF="nope")
    assert code == 0 and "::warning::Skipping" in out
    code, out = run(repo, CONTENT_CHECKS_BUNDLE="true")
    assert code == 0 and "needs its own caller" in out


def test_declared_defaults_agree():
    root = HERE.parent.parent
    for path in ("check-errata-label/action.yml", ".github/workflows/check-errata-label.yml"):
        text = (root / path).read_text()
        assert f"default: '{cel.DEFAULT_CONTENT_PATHS}'" in text, path
        assert f"default: {cel.DEFAULT_LABEL}\n" in text, path
        fail = text.split("\n      fail:\n" if "workflows" in path else "\n  fail:\n")[1]
        default = next(x for x in fail.splitlines() if x.strip().startswith("default:"))
        assert default.split(":")[1].strip().strip("'") == str(cel._DEFAULT_FAIL).lower(), path
