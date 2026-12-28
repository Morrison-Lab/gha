"""Unit tests for check-silent-chunks' neighboring-chunks rule (gha#1253).

Covers the two findings (one step split, and languages outside a tabset)
beside the near misses that pass: a reason to split, code that reads the other
language's objects, a hidden or empty chunk, and anything readers see between
the two chunks.  Also covers the switch that turns the rule on, diff scoping
over a pair, and the input's wiring.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_silent_chunks_adjacent", _DIR / "check-silent-chunks.py"
)
assert _spec is not None and _spec.loader is not None
csl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(csl)

FENCE = "`" * 3
ALLOW = "<!-- check-silent-chunks: allow: two separate questions -->\n"


def chunk(header: str = "r", body: str = "print(1)") -> str:
    return f"{FENCE}{{{header}}}\n{body}\n{FENCE}\n"


R, PY, JL = chunk(), chunk("python"), chunk("julia", "println(1)")


def pairs(text: str):
    """The line spans of the neighboring-chunk findings."""
    return [(f.pair.first.start, f.start) for f in csl.scan_file(text.split("\n"), True)
            if f.pair]


# -- one language: a split step ----------------------------------------------

@pytest.mark.parametrize("text", [
    R + "\n" + R,
    PY + PY,
    chunk("r setup") + "\n" + R,
    chunk("r", "#| label: fit-model\nprint(1)") + "\n" + R,
    R + "\n<!-- a note for authors -->\n\n" + R,
    R + "\n<!-- a note on `lm()` -->\n\n" + R,
    "::: {.panel-tabset}\n\n### R\n\n" + R + "\n" + R + "\n:::\n",
])
def test_split_step_is_flagged(text):
    assert len(pairs(text)) == 1


@pytest.mark.parametrize("second", [
    chunk("r", "#| label: fig-b\nprint(1)"),
    chunk("r", "#| code-fold: false\nprint(1)"),
    chunk("r plot-fit"),
    chunk("r \"plot-fit\""),
    chunk("r plot the fit"),
    chunk("r, plot-fit"),
    chunk("r, fig.width = 4"),
])
def test_second_chunk_with_a_label_or_option_passes(second):
    assert pairs(R + "\n" + second) == []


def test_a_named_option_is_not_read_as_a_label():
    assert csl.header_options("fig.width=4, echo=TRUE") == {"fig.width": "4", "echo": "TRUE"}


@pytest.mark.parametrize("first", [
    chunk("r", "#| label: fig-a\nprint(1)"),
    chunk("r fig-a"),
    chunk("r", "#| label: tbl-a\nprint(1)"),
    chunk("r", "#| label: 'lst-a'\nprint(1)"),
    chunk("r", "#| context: server\nprint(1)"),
])
def test_first_chunk_whose_options_would_cover_both_passes(first):
    assert pairs(first + "\n" + R) == []


def test_each_neighbor_of_a_run_is_flagged_once():
    assert pairs(R + "\n" + R + "\n" + R) == [(1, 5), (5, 9)]


# -- two languages: outside a tabset ------------------------------------------

@pytest.mark.parametrize("text", [
    R + "\n" + PY,
    PY + "\n" + JL,
    R + "\n" + chunk("python", "#| code-fold: false\nprint(1)"),
    "::: {#exm-a}\n\n" + R + "\n" + PY + "\n:::\n",
    "::: {.panel-tabset}\n\n### R\n\n" + R + "\n:::\n\n" + R + "\n" + PY,
])
def test_two_languages_outside_a_tabset_are_flagged(text):
    assert len(pairs(text)) == 1


@pytest.mark.parametrize("text", [
    "::: {.panel-tabset group=\"language\"}\n\n### Both\n\n" + R + "\n" + PY + "\n:::\n",
    "::: panel-tabset\n\n### Both\n\n" + R + "\n" + PY + "\n:::\n",
    ":::: {.panel-tabset}\n\n### Both\n\n::: {.x}\n" + R + "\n" + PY + "\n:::\n\n::::\n",
])
def test_two_languages_in_a_tab_pass(text):
    assert pairs(text) == []


@pytest.mark.parametrize("text", [
    R + "\n" + chunk("python", "print(r.fit)"),
    R + "\n" + chunk("python", "print(r[\"fit\"])"),
    chunk("r", "py$fit") + "\n" + PY,
    R + "\n" + chunk("python", "r = np.corrcoef(x, y)\nr[0, 1]"),
    PY + "\n" + chunk("r", "py$fit"),
    PY + "\n" + chunk("r", "fit <- reticulate::py$fit\nfit"),
    PY + "\n" + chunk("r", "py <- reticulate::py\n1"),
    PY + "\n" + chunk("r", "cat(\"# \", py$fit)"),
    R + "\n" + chunk("python", "print('# it\\'s', r.fit)  # done"),
])
def test_code_that_reads_the_other_language_passes(text):
    assert pairs(text) == []


@pytest.mark.parametrize("second", [
    chunk("python", "print(err.fit)"),
    chunk("python", "print(1)  # like r.fit"),
    chunk("python", "print('#')  # like r.fit"),
    chunk("python", "print(x.r.fit)"),
])
def test_a_name_that_only_resembles_reticulate_is_flagged(second):
    assert len(pairs(R + "\n" + second)) == 1


# -- what counts as neighboring and shown -------------------------------------

@pytest.mark.parametrize("between", [
    "\nThen:\n\n",
    "\n`x`\n\n",
    "\n### Next\n\n",
    "\n:::\n\n",
    "\n" + FENCE + "\nplain\n" + FENCE + "\n\n",
    "\n" + chunk("mermaid", "graph LR") + "\n",
])
def test_anything_between_the_chunks_passes(between):
    assert pairs(R + between + R) == []


@pytest.mark.parametrize("hidden", [
    chunk("r", "#| include: false\nprint(1)"),
    chunk("r, echo=FALSE", "print(1)"),
    chunk("r", "#| eval: false\nprint(1)"),
    chunk("r setup", ""),
    chunk("r", "#| label: from-file"),
])
def test_hidden_or_empty_chunk_is_no_neighbor(hidden):
    assert pairs(hidden + "\n" + R) == []


@pytest.mark.parametrize("code", ["happy$fit", "x$py$fit"])
def test_an_r_column_that_only_resembles_reticulate_is_flagged(code):
    assert len(pairs(PY + "\n" + chunk("r", code))) == 1


def test_hidden_chunk_in_another_language_is_no_neighbor():
    hidden = chunk("r", "#| include: false\nprint(1)")
    assert pairs(hidden + "\n" + PY) == []
    assert pairs(PY + "\n" + hidden) == []


def test_allow_comment_exempts_the_pair():
    assert pairs(R + "\n" + ALLOW + R) == []
    assert len(pairs(R + "\n" + ALLOW.replace("two separate questions ", "") + R)) == 1


def test_julia_chunk_is_never_called_silent():
    assert csl.scan_file(chunk("julia", "x = 1").split("\n"), True) == []


# -- the switch, diff scoping and wiring --------------------------------------

def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    _git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    for name in ("BASE_REF", "GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE",
                 "ADJACENT_CHUNKS"):
        monkeypatch.delenv(f"CSL_{name}", raising=False)
    (tmp_path / "page.qmd").write_text("Intro.\n\n" + R + "\n" + R, encoding="utf-8")
    _git(tmp_path, "add", "page.qmd")
    _git(tmp_path, "commit", "-q", "-m", "c")
    return tmp_path


def test_rule_is_on_by_default(repo, monkeypatch, capsys):
    monkeypatch.setenv("CSL_WHOLE_TREE", "true")
    monkeypatch.setenv("CSL_FAIL", "true")
    monkeypatch.setenv("CSL_ADJACENT_CHUNKS", "false")
    assert csl.main() == 0
    monkeypatch.delenv("CSL_ADJACENT_CHUNKS")
    assert csl.main() == 1
    assert "::error file=page.qmd,line=7::This R chunk directly follows the R " \
        "chunk on line 3." in capsys.readouterr().out


@pytest.mark.parametrize("old, new, expected", [
    ("Intro.", "Opening.", []),
    ("{r}", "{r renamed}", []),
    ("{r}", "{python}", [7]),
    ("print(1)\n" + FENCE + "\n\n", "print(2)\n" + FENCE + "\n\n", [7]),
])
def test_pair_is_reported_when_either_chunk_changes(repo, old, new, expected):
    page = repo / "page.qmd"
    page.write_text(page.read_text(encoding="utf-8").replace(old, new, 1),
                    encoding="utf-8")
    report = csl.run_check("HEAD", csl.DEFAULT_GLOBS.split(), [], False, True)
    assert [f.start for _, f in report.findings] == expected


def scan_diff(repo, text, name="page.qmd", ignores=()):
    """The files and lines reported once ``name`` holds ``text``."""
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    report = csl.run_check("HEAD", csl.DEFAULT_GLOBS.split(),
                           csl.diffscope.compile_ignores(list(ignores)), False, True)
    return [(rel, f.start) for rel, f in report.findings]


def test_pair_made_by_deleting_text_is_reported(repo):
    scan_diff(repo, "Intro.\n\n" + R + "\nThen:\n\n" + R)
    _git(repo, "commit", "-q", "-m", "text between")
    assert scan_diff(repo, "Intro.\n\n" + R + "\n" + R) == [("page.qmd", 7)]


def test_new_pair_is_reported_when_the_diff_deletes_the_same_lines(repo):
    alone = chunk("r", "print(9)")
    scan_diff(repo, "Intro.\n\n" + R + "\nMore.\n\n" + alone)
    _git(repo, "commit", "-q", "-m", "one chunk apart")
    assert scan_diff(repo, "Intro.\n\n" + R + "\n" + alone + "\nMore.\n") == [("page.qmd", 7)]


def test_moved_pair_is_not_reported_but_a_copy_is(repo):
    scan_diff(repo, R + "\n" + R, "new.qmd")
    assert scan_diff(repo, "Intro.\n") == []
    assert scan_diff(repo, "Intro.\n\n" + R + "\n" + R + "\nMore.\n") == [
        ("new.qmd", 5), ("page.qmd", 7)]


def test_pair_moved_out_of_an_ignored_page_is_reported(repo):
    scan_diff(repo, "Intro.\n")
    assert scan_diff(repo, R + "\n" + R, "new.qmd") == []
    assert scan_diff(repo, R + "\n" + R, "new.qmd", ["page.qmd"]) == [("new.qmd", 5)]


def test_input_reaches_the_script_and_is_on_everywhere():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-silent-chunks.yml").read_text(encoding="utf-8")
    assert "CSL_ADJACENT_CHUNKS: ${{ inputs.adjacent-chunks }}" in action
    assert "adjacent-chunks: ${{ inputs.adjacent-chunks }}" in workflow
    assert "default: 'true'" in action.split("  adjacent-chunks:")[1].split("  fail:")[0]
    assert "default: true" in workflow.split("      adjacent-chunks:")[1].split("      fail:")[0]
