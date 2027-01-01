"""Tests for check-definition-comparison. Run: python3 -m pytest check-definition-comparison/tests/ -q"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check-definition-comparison.py"

DEF = "::: {#def-proof}\n\n#### Proof of a claim\n\nA **proof** is a [list](a.qmd) of statements (@def-claim).\n\n$$x = 1$$ {#eq-a}\n\n:::\n"
NEW = DEF.replace("list", "finite list")
WIKI = '[Wikipedia](https://en.wikipedia.org/wiki/Formal_proof) "a finite sequence of sentences"'
BOOK = 'https://example.edu/book.pdf "a chain of logical deductions"'
GOOD = f"Definition compared: proof: {WIKI}, {BOOK}. Difference: none."


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],  # phi-allow
                   cwd=repo, check=True, capture_output=True)


def write(repo, name, text):
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    write(tmp_path, "a.qmd", "# Page\n\n" + DEF)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def run(repo, body="", **env):
    git(repo, "add", "-A")
    base = {k: v for k, v in os.environ.items() if k not in ("PR_BODY_TOKEN", "CONTENT_CHECKS_BUNDLE")}
    settings = {"BASE_REF": "HEAD", "PR_BODY": body, **env}
    done = subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=repo, capture_output=True, text=True, check=False,
        env={**base, **{k if k == "CONTENT_CHECKS_BUNDLE" else f"DEFINITION_COMPARISON_{k}": v
                        for k, v in settings.items()}})
    assert not done.stderr
    return done.returncode, done.stdout


@pytest.mark.parametrize("body", [
    GOOD,
    f"Intro.\r\n\r\n- **Definition compared:** {GOOD.split(': ', 1)[1]}\r\n",
    GOOD.replace(", https", ",\nhttps"),
    GOOD.replace("proof:", "def-proof:", 1),
    GOOD.replace("proof:", "the *Proof of a claim*:", 1),
    GOOD.replace("proof:", "Proofs:", 1),
    GOOD.replace('"', "“", 1).replace('"', "”", 1),
    GOOD.replace("none.", "ours requires a finite list."),
    f"Definition compared: proof: {BOOK}, none other: derivation, demonstration. Difference: none.",
    "Definition compared: proof: none: derivation, demonstration",
    "Definition compared: proof: same meaning: a shorter sentence",
    "Definition compared: axiom, proof: same meaning: a shorter sentence",
    GOOD.replace("Definition compared: proof:", "1. **Definition compared: proof:**"),
    f"> - {GOOD}",
    f"+ {GOOD}",
    GOOD.replace("proof:", "@def-proof:", 1),
    GOOD.replace("a chain of", 'a "chain" of'),
    GOOD.replace("a chain of logical deductions", "$p_n$"),
    GOOD.replace('pdf "a', 'pdf, p.\n12. "a'),
    f"```js``` is code.\n\n{GOOD}",
    GOOD.replace("[Wikipedia]", "[Set Difference: overview]").replace("a chain", "symmetric difference: a chain"),
])
def test_accepted_lines(repo, body):
    write(repo, "a.qmd", NEW)
    assert run(repo, body)[0] == 0


@pytest.mark.parametrize("body, lack", [
    ("", "has no 'Definition compared:' line"),
    (GOOD.replace("proof:", "axiom:", 1), "has no 'Definition compared:' line"),
    (f"```\n{GOOD}\n```", "has no 'Definition compared:' line"),
    (f"<!-- {GOOD} -->", "has no 'Definition compared:' line"),
    # A comparison is for one term; only "same meaning" can name several.
    (GOOD.replace("proof:", "axiom, proof:", 1), "has no 'Definition compared:' line"),
    (f"Definition compared: proof: {WIKI}. Difference: none.", "1 of the 2 sources"),
    (f"Definition compared: proof: {WIKI}, {WIKI}. Difference: none.", "1 of the 2 sources"),
    (GOOD.replace(' "a chain of logical deductions"', ""), "1 of the 2 sources"),
    (GOOD.replace("example.edu", "morrison-lab.github.io"), "1 of the 2 sources"),
    (GOOD.replace("example.edu", "github.com/Morrison-Lab"), "1 of the 2 sources"),
    (f"Definition compared: proof: {BOOK}, none other: . Difference: none.", "1 of the 2 sources"),
    (GOOD.replace(" Difference: none.", ""), "does not end with 'Difference"),
    (GOOD.replace("none.", ""), "does not end with 'Difference"),
    (GOOD.replace(' "a chain of logical deductions"', "").replace("none.", 'ours says "finite list".'),
     "1 of the 2 sources"),
    (GOOD.replace("a chain of logical deductions", "<its defining words>").replace("none.", 'ours says "finite list".'),
     "1 of the 2 sources"),
    (GOOD.replace(WIKI, "https://a.example/x").replace(BOOK, f'["Trees" book]({BOOK.replace(" ", ") ", 1)}'),
     "1 of the 2 sources"),
    ("Definition compared: proof: same meaning: <reason>\nCloses #33 please", "gives no reason"),
    # The template, with some parts not filled in.
    (GOOD.replace("a chain of logical deductions", "<its defining words>"), "1 of the 2 sources"),
    (GOOD.replace("none.", "<none, or what differs and why>."), "does not end with 'Difference"),
    (f"Definition compared: proof: {BOOK}, none other: <names searched>. Difference: none.", "1 of the 2 sources"),
    ("Definition compared: proof: none: <names searched>", "gives no reason"),
    ("Definition compared: proof: same meaning: <reason>", "gives no reason"),
    (GOOD.replace('book.pdf "a chain of logical deductions"', 'b "A book")').replace("https://ex", "[b](https://ex"),
     "1 of the 2 sources"),
    (GOOD.replace(BOOK, WIKI.replace("en.", "en.m.")), "1 of the 2 sources"),
    ("Definition compared: proof: none:", "gives no reason"),
    ("Definition compared: proof: same meaning: ok", "gives no reason"),
    # A blank line or a new list item ends the record.
    (f"Definition compared: proof: {WIKI},\n\n{BOOK}. Difference: none.", "1 of the 2 sources"),
    (f"- Definition compared: proof: {WIKI},\n- {BOOK}. Difference: none.", "1 of the 2 sources"),
])
def test_rejected_lines(repo, body, lack):
    write(repo, "a.qmd", NEW)
    code, out = run(repo, body)
    assert code == 1
    assert lack in out
    assert "::error file=a.qmd,line=1," in out


@pytest.mark.parametrize("text", [
    DEF.replace("[list](a.qmd)", "[list](b.qmd)"),
    DEF.replace("[list](a.qmd)", "list"),
    DEF.replace(" (@def-claim)", ""),
    DEF.replace(" (@def-claim)", " [@book, p. 3]"),
    DEF.replace(" {#eq-a}", " {#eq-b}"),
    DEF.replace("[list](a.qmd)", '[list](a.qmd){target="_blank"}'),
    DEF.replace("[list](a.qmd)", "[list][a]"),
    DEF.replace("[list](a.qmd)", "[list](https://e.org/P_(x)){.a}"),
    DEF.replace("[list](a.qmd)", "[list]{#sec-x}"),
    DEF.replace("statements", "statements[^1]"),
    DEF.replace("(@def-claim)", "(@def-claim and @def-b)"),
    DEF.replace("**proof**", "__proof__"),
    DEF.replace("$$x = 1$$", "$$\nx =\n1.\n$$"),
    DEF.replace("x = 1", "x = 1 \\label{eq:a}"),
    DEF.replace("\n:::", "\n#| label: fig-a\n:::"),
    DEF.replace("**proof**", "*proof*"),
    DEF.replace("of statements", "of\nstatements,"),
    DEF.replace("####", "##"),
    DEF.replace("\n:::", "\n<!-- why -->\n:::"),
    DEF.replace("#def-proof", "#def-argument"),
    "New text.\n\n" + DEF,
    "```markdown\n" + NEW + "```\n" + DEF,
    "::: {.recall}\n\n" + NEW + "\n:::\n\n" + DEF,
    "::: {#rem-a}\n\nA new remark.\n\n:::\n\n" + DEF,
])
def test_what_is_not_a_change(repo, text):
    write(repo, "a.qmd", text)
    code, out = run(repo)
    assert (code, "adds or changes 0 definition(s)" in out) == (0, True)


@pytest.mark.parametrize("text", [
    DEF.replace("x = 1", "x = 2"),
    DEF.replace("x = 1", "x* = 1"),
    DEF.replace("of statements", "of @def-claim"),
    DEF.replace("of statements", "of `f*` statements"),
    "```r``` is code.\n\n" + NEW,
    DEF.replace("of statements", "of some statements"),
    DEF.replace("\n\n:::", "\n\n::: {.note}\n\nIt ends.\n\n:::\n\n:::"),
    DEF + "\n::: {#def-axiom}\n\nAn **axiom** is a starting point.\n\n:::\n",
    "::: {.recall}\n\nOld.\n\n:::\n\n" + NEW,
    DEF.replace("{#def-proof}", '{#def-proof\n  title="Proof"}').replace("list", "chain"),
])
def test_what_is_a_change(repo, text):
    write(repo, "a.qmd", text)
    code, out = run(repo)
    assert (code, "adds or changes 1 definition(s)" in out) == (1, True)


def test_a_bare_reference_reads_as_its_term(repo):
    write(repo, "a.qmd", DEF.replace("[list](a.qmd)", "@def-list"))
    assert run(repo)[0] == 0
    git(repo, "commit", "-qam", "refer")
    write(repo, "a.qmd", DEF.replace("[list](a.qmd)", "@mcs:def-set"))
    assert run(repo)[0] == 1


@pytest.mark.parametrize("old, new, code", [
    ("$M[i][j]$", "$M[i][k]$", 1),
    ("$F[x](y)$", "$F[x](z)$", 1),
    ("`m[i][j]`", "`m[i][k]`", 1),
    ("[`f`](a.qmd)", "`f`", 0),
    ("(a part)", "(a part.)", 0),
    ("`(f x)`", "`(fx)`", 1),
])
def test_math_and_code_are_compared_as_written(repo, old, new, code):
    write(repo, "a.qmd", DEF.replace("statements", old))
    git(repo, "commit", "-qam", "base")
    write(repo, "a.qmd", DEF.replace("statements", new))
    assert run(repo)[0] == code


def test_a_moved_definition_passes(repo):
    (repo / "a.qmd").unlink()
    write(repo, "chapters/_proof_def.qmd", DEF)
    assert run(repo)[0] == 0


def test_each_definition_needs_its_own_line(repo):
    write(repo, "a.qmd", NEW + "\n::: {#def-axiom}\n\nAn **axiom** is a starting point.\n\n:::\n")
    code, out = run(repo, GOOD)
    assert code == 1
    assert "definition of 'axiom'" in out
    assert "definition of 'proof'" not in out


TREE = "\n::: {#def-tree}\n\n#### Tree: a kind of graph\n\nA **tree** is a **graph** with no cycle.\n\n:::\n"
GRAPH = "\n::: {#def-graph}\n\nA **graph** has vertices and edges.\n\n:::\n"
HEIGHT = "\n::: {#def-%s-height}\n\nThe **height** of a %s is a count.\n\n:::\n"


@pytest.mark.parametrize("text, term, flagged", [
    (TREE + GRAPH, "graph", ["tree"]),
    (TREE, "graph", []),
    (TREE.replace("# Tree", "# Plant"), "Plant: a kind of graph", []),
    # A title outranks a bold word.
    (TREE + GRAPH.replace("def-graph}", "def-network}\n\n#### Graph"), "graph", ["tree"]),
    (HEIGHT % ("tree", "tree") + HEIGHT % ("heap", "heap"), "height", ["tree height", "heap height"]),
    (HEIGHT % ("tree", "tree") + HEIGHT % ("heap", "heap"), "heap height", ["tree height"]),
])
def test_a_line_covers_the_definition_it_fits_best(repo, text, term, flagged):
    write(repo, "b.qmd", text)
    _, out = run(repo, GOOD.replace("proof:", f"{term}:", 1))
    assert [line.split("definition of '")[1].split("'")[0] for line in out.splitlines() if "::error" in line] == flagged


def test_a_definition_restored_from_an_ignored_page_is_new(repo):
    (repo / "a.qmd").unlink()
    write(repo, "b.qmd", DEF)
    assert run(repo, PATHS_IGNORE="a.qmd")[0] == 1


@pytest.mark.parametrize("env, code", [
    ({}, 1),
    ({"FAIL": "false"}, 0),
    ({"GLOBS": "chapters/*.qmd"}, 0),
    ({"PATHS_IGNORE": "a.qmd"}, 0),
    ({"BASE_REF": ""}, 0),
    ({"BASE_REF": "no-such-ref"}, 0),
    ({"CONTENT_CHECKS_BUNDLE": "true"}, 0),
])
def test_inputs(repo, env, code):
    write(repo, "a.qmd", NEW)
    assert run(repo, **env)[0] == code


def test_own_sites_replace_the_default(repo):
    write(repo, "a.qmd", NEW)
    assert run(repo, GOOD, OWN_SITES="example.edu")[0] == 1
    assert run(repo, GOOD.replace("example.edu", "morrison-lab.github.io"), OWN_SITES="example.edu")[0] == 0


def test_a_bad_ref_warns(repo):
    write(repo, "a.qmd", NEW)
    assert "::warning::Skipping" in run(repo, BASE_REF="no-such-ref")[1]


def test_attributes_on_a_second_line_are_not_the_definition(repo):
    wrapped = DEF.replace("{#def-proof}", '{#def-proof\n  title="Proof"}')
    write(repo, "a.qmd", wrapped)
    git(repo, "commit", "-qam", "wrap")
    write(repo, "a.qmd", wrapped.replace('title="Proof"', 'title="Proofs"'))
    assert run(repo)[0] == 0
