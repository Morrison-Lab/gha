"""Unit tests for check-lab-method.

Covers which heading words name a method, how a word matches the exercises
(prefix stems, code identifiers, a word that merely contains the stem), which
divs count as exercises, section extents with nested headings, code fences,
include expansion, the exemption comment, the `terms` table, diff scoping
(an untouched section is not reflagged; a touched heading or exercise is),
the skip-not-fall-back guard, the exit codes, and the defaults that the
action, the reusable workflow and the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest
import yaml

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_lab_method", _DIR / "check-lab-method.py"
)
assert _spec is not None and _spec.loader is not None
clm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(clm)

PATTERN = clm.exercise_re(clm.DEFAULT_PREFIXES.split())
STOP = set(clm.STOPWORDS)


def flat_of(text: str):
    return [clm.Line("p.qmd", n, t) for n, t in enumerate(text.split("\n"), 1)]


def findings_of(text: str, table=None, keep=None):
    found, _ = clm.check_page(flat_of(text), PATTERN, STOP, table or [], "p.qmd", keep)
    return found


# -- which heading words name a method ----------------------------------------

@pytest.mark.parametrize("heading, words", [
    ("Discriminant analysis", ["discriminant"]),
    ("Linear and quadratic discriminant analysis", ["linear", "quadratic", "discriminant"]),
    ("Load and explore the data", []),
    ("Fitting a model", []),
    ("Lab 3: Bootstrap", ["bootstrap"]),
    ("Introduction", []),
    ("[Cross-validation](cv.qmd) {#sec-cv}", ["cross", "validation", "crossvalidation"]),
    ("K-means <!-- check-and-in-titles: allow: moved --> {#sec-k}", ["mean", "kmean"]),
    ("Fitting SVMs and $\\hat{\\beta}$", ["svm"]),
    ("Before you begin", []),
    ("Look at the packages", []),
])
def test_content_words(heading, words):
    assert clm.content_words(clm.heading_text(heading), STOP) == words


# -- how a word matches ------------------------------------------------------

@pytest.mark.parametrize("term, text, hit", [
    ("clustering", "Run kmeans to cluster the points.", True),
    ("regression", "Use `lm()` for a regress model", True),
    ("lda", "fit <- MASS::lda(y ~ x)", True),
    ("lda", "fit_lda <- 1", True),
    ("lda", "an elda value", False),
    ("bootstrap", "Resample with replacement.", False),
    ("pca", "the PCA scores", True),
])
def test_uses_any(term, text, hit):
    assert clm.uses_any(text, [term]) is hit


# -- which sections are flagged ---------------------------------------------

LDA_MISS = (
    "## Discriminant analysis\n\n"
    "::: {#exr-load}\nLoad the data and plot the classes.\n:::\n"
)


def test_section_whose_exercises_never_name_the_method_is_flagged():
    found = findings_of(LDA_MISS)
    assert [(f.heading, f.line, f.exercises) for f in found] == [("Discriminant analysis", 1, 1)]


def test_section_whose_exercise_prose_names_the_method_passes():
    text = LDA_MISS.replace("plot the classes", "fit a discriminant analysis model")
    assert findings_of(text) == []


def test_a_code_chunk_inside_the_exercise_counts():
    text = ("## Discriminant analysis (LDA)\n\n::: {#exr-fit}\nFit it.\n\n"
            "```{r}\nfit <- MASS::lda(y ~ x, data)\n```\n:::\n")
    assert findings_of(text) == []


def test_section_with_no_exercise_is_skipped():
    assert findings_of("## Discriminant analysis\n\nProse only.\n") == []


def test_a_section_does_not_borrow_its_next_sibling_exercise():
    text = ("## Bootstrap\n\n::: {#exr-a}\nPlot it.\n:::\n\n"
            "## Permutation tests\n\n::: {#exr-b}\nUse the bootstrap and a permutation test.\n:::\n")
    assert [f.heading for f in findings_of(text)] == ["Bootstrap"]


TITLED = ("## Discriminant analysis\n\n"
          "::: {#exr-fit}\n#### Confusion matrix\n\nFit a discriminant analysis model.\n:::\n\n"
          "::: {#exr-roc}\n#### ROC curve\n\nDraw the curve.\n:::\n")


def test_a_hyphenated_heading_matches_its_joined_function_name():
    text = "## K-means\n\n::: {#exr-a}\nRun `kmeans(x, 3)`.\n:::\n"
    assert findings_of(text) == []


def test_an_exercise_title_is_not_a_section_heading():
    assert [f.heading for f in findings_of(TITLED)] == []


def test_an_exercise_title_counts_as_exercise_text():
    text = "## Bootstrap\n\n::: {#exr-a}\n### The bootstrap\n\nDraw samples.\n:::\n"
    assert findings_of(text) == []


def test_a_callout_title_is_not_a_section():
    text = ("## Bootstrap\n\n::: {.callout-tip}\n## Random seeds\nSet one.\n:::\n\n"
            "::: {#exr-a}\nUse the bootstrap.\n:::\n")
    assert findings_of(text) == []


def test_a_section_does_not_borrow_a_sibling_that_names_no_method():
    text = ("## Bootstrap\n\n::: {#exr-a}\nPlot it.\n:::\n\n"
            "## Setup\n\n::: {#exr-b}\nUse the bootstrap.\n:::\n")
    assert [f.heading for f in findings_of(text)] == ["Bootstrap"]


def test_an_umbrella_heading_defers_to_its_subsections():
    text = ("## Classification\n\n### LDA\n\n::: {#exr-a}\nCall `lda()`.\n:::\n\n"
            "### KNN\n\n::: {#exr-b}\nCall `knn()`.\n:::\n")
    assert findings_of(text) == []


def test_front_matter_and_commented_out_content_are_not_read(tmp_path):
    page = tmp_path / "a-lab.qmd"
    page.write_text("---\n# shared slides settings\ntitle: x\n---\n\n"
                    "<!--\n## Bootstrap\n\n::: {#exr-a}\nPlot.\n:::\n-->\n\n"
                    "::: {#exr-b}\nPlot.\n:::\n")
    flat = list(clm.flatten(str(page), []))
    assert findings_of("\n".join(line.text for line in flat)) == []


def test_a_root_relative_include_is_followed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ch").mkdir()
    (tmp_path / "ch" / "_e.qmd").write_text("::: {#exr-a}\nPlot.\n:::\n")
    (tmp_path / "ch" / "a-lab.qmd").write_text("## Bootstrap\n\n{{< include /ch/_e.qmd >}}\n")
    flat = list(clm.flatten("ch/a-lab.qmd", []))
    assert [f.heading for f in findings_of("\n".join(line.text for line in flat))] == ["Bootstrap"]


def test_heading_inside_a_code_fence_is_not_a_heading():
    text = "```r\n## Bootstrap\n```\n\n::: {#exr-a}\nPlot it.\n:::\n"
    assert findings_of(text) == []


def test_terms_table_adds_a_name_for_a_heading():
    text = "## Principal components\n\n::: {#exr-a}\nRun `prcomp(x)`.\n:::\n"
    assert len(findings_of(text)) == 1
    table = clm.parse_terms("principal component: prcomp, pca")
    assert findings_of(text, table) == []


# -- exemptions --------------------------------------------------------------

@pytest.mark.parametrize("heading, exercise", [
    ("Qualitative predictors", "Lab: a category with three levels"),
    ("A resampling approach", "Lab: a permutation test for one gene"),
    ("Principal components", "`prcomp(x)`"),
])
def test_built_in_names_for_a_method(heading, exercise):
    page = f"# {heading}\n\n::: {{#exr-a}}\n\n{exercise}\n\n:::"
    assert findings_of(page)
    assert not findings_of(page, clm.parse_terms(clm.DEFAULT_TERMS))


@pytest.mark.parametrize("count, words", [
    (1, "its exercise does not use the method"),
    (4, "none of its 4 exercises uses the method"),
])
def test_message_negates_once(count, words):
    assert words in clm.format_message(clm.Finding("p.qmd", 1, "p.qmd", "LDA", ["lda"], count))


def test_exemption_with_a_reason_on_a_later_line():
    text = ("## Bootstrap\n\n<!-- lab-method-ok: the exercise is in the next lab -->\n"
            "::: {#exr-a}\nPlot it.\n:::\n")
    assert findings_of(text) == []


def test_exemption_without_a_reason_does_not_count():
    text = "## Bootstrap\n<!-- lab-method-ok: -->\n::: {#exr-a}\nPlot it.\n:::\n"
    assert len(findings_of(text)) == 1


# -- the repository-level runs -----------------------------------------------

def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path, monkeypatch):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow
    git(tmp_path, "config", "user.name", "t")
    sub = tmp_path / "ch" / "_subfiles"
    sub.mkdir(parents=True)
    (sub / "_exr-lda.qmd").write_text("::: {#exr-lda}\nPlot the classes.\n:::\n")
    (sub / "_exr-boot.qmd").write_text("::: {#exr-boot}\nResample with the bootstrap.\n:::\n")
    (tmp_path / "ch" / "fit-lab.qmd").write_text(
        "# Lab\n\n## Discriminant analysis\n\n{{< include _subfiles/_exr-lda.qmd >}}\n\n"
        "## Bootstrap\n\n{{< include _subfiles/_exr-boot.qmd >}}\n")
    (tmp_path / "ch" / "notes.qmd").write_text(LDA_MISS)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(base_ref="", whole_tree=False, ignores=None, table=None):
    return clm.run_check(base_ref, ["*-lab.qmd"], clm.DEFAULT_PREFIXES.split(),
                         STOP, table or [], ignores or [], whole_tree)


def test_whole_tree_follows_includes_and_reports_the_heading(repo):
    report = run(whole_tree=True)
    assert [(f.path, f.line, f.heading) for f in report.findings] == \
        [("ch/fit-lab.qmd", 3, "Discriminant analysis")]
    assert report.pages == 1 and report.files == 3 and report.sections == 2


def test_untouched_sections_are_not_reflagged(repo):
    git(repo, "checkout", "-q", "-b", "topic")
    (repo / "ch" / "other.qmd").write_text("x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "other")
    assert run("main").findings == []


def test_an_edited_exercise_in_an_included_file_reflags_its_section(repo):
    git(repo, "checkout", "-q", "-b", "topic")
    (repo / "ch" / "_subfiles" / "_exr-lda.qmd").write_text(
        "::: {#exr-lda}\nPlot the classes again.\n:::\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "edit")
    report = run("main")
    assert [f.heading for f in report.findings] == ["Discriminant analysis"]


def test_an_edited_heading_reflags_its_section(repo):
    git(repo, "checkout", "-q", "-b", "topic")
    page = repo / "ch" / "fit-lab.qmd"
    page.write_text(page.read_text().replace("## Discriminant analysis",
                                             "## Discriminant analyses"))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "retitle")
    assert [f.line for f in run("main").findings] == [3]


def test_a_moved_line_is_not_new(repo):
    git(repo, "checkout", "-q", "-b", "topic")
    page = repo / "ch" / "fit-lab.qmd"
    lines = page.read_text().split("\n")
    page.write_text("\n".join(lines[:2] + lines[6:] + lines[2:6]))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "noop")
    assert run("main").findings == []


def test_ignored_path_is_skipped(repo):
    assert run(whole_tree=True, ignores=clm.diffscope.compile_ignores(["ch/**"])).pages == 0


def test_include_cycle_does_not_loop(repo):
    (repo / "ch" / "_subfiles" / "_a.qmd").write_text("{{< include _b.qmd >}}\n")
    (repo / "ch" / "_subfiles" / "_b.qmd").write_text("{{< include _a.qmd >}}\n")
    (repo / "ch" / "loop-lab.qmd").write_text("# Lab\n\n{{< include _subfiles/_a.qmd >}}\n")
    git(repo, "add", "-A")
    assert run(whole_tree=True).pages == 2


def test_no_base_ref_skips_instead_of_scanning(repo):
    assert run("").skipped


# -- the exit codes ----------------------------------------------------------

def run_main(monkeypatch, capsys, **env):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    code = clm.main()
    return code, capsys.readouterr().out


def test_warning_by_default_exits_zero(repo, monkeypatch, capsys):
    code, out = run_main(monkeypatch, capsys, CLM_WHOLE_TREE="true")
    assert code == 0 and "::warning file=ch/fit-lab.qmd,line=3::" in out


def test_fail_true_exits_one(repo, monkeypatch, capsys):
    code, out = run_main(monkeypatch, capsys, CLM_WHOLE_TREE="true", CLM_FAIL="true")
    assert code == 1 and "::error file=ch/fit-lab.qmd,line=3::" in out


def test_clean_run_says_so(repo, monkeypatch, capsys):
    code, out = run_main(monkeypatch, capsys, CLM_WHOLE_TREE="true",
                         CLM_FAIL="true", CLM_TERMS="discriminant: classes")
    assert code == 0 and "No lab section" in out


def test_pages_input_reaches_the_script(repo, monkeypatch, capsys):
    code, out = run_main(monkeypatch, capsys, CLM_WHOLE_TREE="true",
                         CLM_FAIL="true", CLM_PAGES="*-handout.qmd")
    assert code == 0 and "0 lab page(s)" in out


def test_built_in_names_reach_main_beside_the_terms_input(repo, monkeypatch, capsys):
    Path("x-lab.qmd").write_text(
        "# A resampling approach\n\n::: {#exr-a}\n\nRun a permutation test.\n\n:::\n\n"
        "# Trees\n\n::: {#exr-b}\n\nCall `rpart()`.\n\n:::\n", encoding="utf-8")
    git(repo, "add", "-A")
    env = {"CLM_WHOLE_TREE": "true", "CLM_PAGES": "x-lab.qmd"}
    _, out = run_main(monkeypatch, capsys, **env)
    assert "'Trees'" in out and "resampling" not in out
    _, out = run_main(monkeypatch, capsys, **env, CLM_TERMS="trees: rpart")
    assert "::warning" not in out


def test_stopwords_input_reaches_the_script(repo, monkeypatch, capsys):
    # "Discriminant" is the only content word of the heading, so naming it a
    # stop word leaves a heading with no method, and the section is skipped.
    code, out = run_main(monkeypatch, capsys, CLM_WHOLE_TREE="true",
                         CLM_FAIL="true", CLM_STOPWORDS="Discriminant")
    assert code == 0 and "No lab section" in out


def test_prefixes_input_reaches_the_script(repo, monkeypatch, capsys):
    code, out = run_main(monkeypatch, capsys, CLM_WHOLE_TREE="true",
                         CLM_FAIL="true", CLM_PREFIXES="prb")
    assert code == 0 and "and 0 section(s)" in out
    code, out = run_main(monkeypatch, capsys, CLM_WHOLE_TREE="true",
                         CLM_FAIL="true", CLM_PREFIXES="prb exr")
    assert code == 1 and "ch/fit-lab.qmd,line=3::" in out


# -- inputs that three files must forward ------------------------------------

@pytest.mark.parametrize("name", ["stopwords", "prefixes", "terms", "pages"])
def test_action_and_workflow_forward_each_input(name):
    """A renamed or dropped line would leave the input with no effect."""
    action = yaml.safe_load((_DIR / "action.yml").read_text())
    step = next(s for s in action["runs"]["steps"] if s.get("name") == "Check lab method")
    assert step["env"].get(f"CLM_{name.upper()}") == f"${{{{ inputs.{name} }}}}"
    workflow = yaml.safe_load(
        (_DIR.parent / ".github" / "workflows" / "check-lab-method.yml").read_text())
    uses = [s["with"] for job in workflow["jobs"].values() for s in job["steps"]
            if str(s.get("uses", "")).split("@")[0].endswith("/check-lab-method")]
    assert uses and uses[0][name] == f"${{{{ inputs.{name} }}}}"


# -- defaults that three files must agree on ---------------------------------

def _default(path: Path, name: str, workflow: bool) -> str:
    doc = yaml.safe_load(path.read_text())
    inputs = doc[True]["workflow_call"]["inputs"] if workflow else doc["inputs"]
    return str(inputs[name]["default"]).lower()


@pytest.mark.parametrize("name, expected", [
    ("pages", "*-lab.qmd"),
    ("prefixes", "exr"),
    ("fail", "false"),
])
def test_action_and_workflow_defaults_match_the_script(name, expected):
    action = _DIR / "action.yml"
    workflow = _DIR.parent / ".github" / "workflows" / "check-lab-method.yml"
    assert _default(action, name, False) == expected
    assert _default(workflow, name, True) == expected
    assert {"pages": clm.DEFAULT_PAGES, "prefixes": clm.DEFAULT_PREFIXES,
            "fail": str(clm._DEFAULT_FAIL).lower()}[name] == expected
