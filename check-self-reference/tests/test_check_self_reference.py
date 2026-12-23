"""Unit tests for check-self-reference.

Covers the pattern (structural noun plus a verb that reports what the notes
do), what is not counted (code fences, comments, front matter, the allow
marker, content sentences, figure and table sentences), diff scoping (an
untouched sentence is not reflagged, an added one is), the skip-not-fallback
guard, and the defaults the action and script must agree on.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_self_reference", _DIR / "check-self-reference.py"
)
assert _spec is not None and _spec.loader is not None
srf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(srf)


def flagged(tmp_path, body):
    path = tmp_path / "page.qmd"
    path.write_text(f'---\ntitle: "T"\n---\n\n{body}')
    return [f.line for f in srf.scan_file(str(path))]


@pytest.mark.parametrize("sentence", [
    "This exercise shows that the negative gradient is the best answer.",
    "This exercise and the ones that follow it establish the properties.",
    "These exercises prove the bound.",
    "This chapter covers what a network can represent.",
    "This chapter is about that mixture.",
    "This exercise computes the cost of that precaution.",
    "This exercise handles the multiplication and the activation function.",
    "This section explains the criterion.",
    "This solution derives the update.",
    "Go downhill. This exercise shows which way.",
    "this lecture introduces the model.",
    "The next exercises establish the properties of the sigmoid.",
    "Go downhill. The previous section defined the cost.",
    "The following exercises make this precise.",
    "This page treats one input.",
    "This chapter discusses the bias.",
    "Hastie and Tibshirani open their slides on this topic with a quote.",
    "The authors begin their book with an example.",
    "In this chapter's notation, a hyperplane is a set.",
    "This chapter's $M$ is the number of hidden units.",
    "With this section's $p = 0.8$, the risk is small.",
    "These lectures' ideas recur.",
    "In this chapter’s notation, a hyperplane is a set.",
    # The two sentences of lds#4216, with their links.
    "as the [statistics notes](https://morrison-lab.github.io/sds/"
    "model-validation.html#rem-noise-conditional-covariates) also say.",
    "The [probability notes](https://morrison-lab.github.io/pds/"
    "variance-covariance.html#rem-conditional-marginal-noise) contrast this "
    "noise",
    "The math notes call this set a hyperplane.",
    "As sds shows, the estimate is unbiased.",
    "The page of the statistics notes defines the same sets.",
    "The pds notes separate the two cases.",
])
def test_self_reference_is_flagged(tmp_path, sentence):
    assert flagged(tmp_path, sentence + "\n")


@pytest.mark.parametrize("sentence", [
    "The negative gradient decreases the cost the most.",
    "Table 2 shows the estimates.",
    "This figure shows the fitted curve.",
    "This example shows a pitfall.",
    "This exercise requires the dataset.",
    "The exercise shows nothing, as a word in a longer sentence.",
    "In this exercise we compute the cost.",
    "This exercises the muscles.",
    "This problem does not have a closed form.",
    "This solution shows up twice in the table.",
    "This section does the bookkeeping.",
    "Exercises @exr-a through @exr-b establish the properties.",
    "The next step is to differentiate the cost.",
    "The following equation holds for every x.",
    "In the next section we derive the update.",
    "The door opens their way.",
    "The model starts its training at zero.",
    "The loop ends its course after n steps.",
    "The proof begins its paper trail with a lemma.",
    "The chapter's author is listed on the title page.",
    "In this chapter we write the hyperplane as a set.",
    "`this chapter's` appears only in a code span here.",
    "This page-turner's plot moves fast.",
    # A pointer for reading and a credited proof.
    "The psw notes cover [the structure of a paper](https://x.org/a.html).",
    "The psc notes show how to pin package versions.",
    "The statistics notes prove it as the [theorem](https://x.org/b.html).",
    "See [overfitting](https://x.org/c.html) in the statistics notes.",
    "([proved in the probability notes](https://x.org/d.html)).",
    # Not a notes site.
    "The release notes say that the function moved.",
    "Statistics shows that the estimate is unbiased.",
    "The file `sds shows` is a code span.",
    "MDS shows the clusters, and LDS defines a hidden state.",
    "The path chapters/sds shows the file.",
    "The pds notes are online.",
])
def test_content_sentences_pass(tmp_path, sentence):
    assert flagged(tmp_path, sentence + "\n") == []


@pytest.mark.parametrize("sentence", [
    # The motivating caption (lds#4096), and the others in lds.
    "On the course website, the entries are flat surfaces in one plot.",
    "On the website and in the slides, sliders change all six coefficients.",
    "In the handout, each component is scaled by its largest magnitude.",
    "The cars are points around it. On the website it can be rotated.",
    "- **Static.** In the PDF, the plot has one angle.",
    "In the PDF version, the plot has one angle.",
    "In the HTML version, the plot turns.",
    "In the interactive version, a slider sets the slope.",
    "On the rendered web page, the plot turns.",
])
def test_a_sentence_that_opens_with_the_format_is_a_warning(tmp_path, sentence):
    path = tmp_path / "page.qmd"
    path.write_text(sentence + "\n")
    assert [(f.line, f.warn_only) for f in srf.scan_file(str(path))] == [(1, True)]


@pytest.mark.parametrize("sentence", [
    "An interactive explorer is on the course website's version of this page.",
    "That content is in the slides' speaker notes instead.",
    "On the website of the CDC, the counts are weekly.",
    "In the slides [@hastie2020, slide 4], the axes are swapped.",
    "In the slides from Hastie and Tibshirani, the axes are swapped.",
    "In the pdf, the constant makes the total area 1.",
    "On the page [Noise](noise.qmd), the noise is defined.",
    "In the static model, nothing changes over time.",
    "In the PDFs, the axes are swapped.",
    "`In the slides` is a code span.",
    "On the website, drag the surface. <!-- check-self-reference: allow: how -->",
])
def test_a_format_named_otherwise_passes(tmp_path, sentence):
    assert flagged(tmp_path, sentence + "\n") == []


def chunk_lines(tmp_path, body):
    path = tmp_path / "page.qmd"
    path.write_text(body)
    return [f.line for f in srf.scan_file(str(path))]


def test_a_caption_in_a_chunk_option_is_read(tmp_path):
    assert chunk_lines(tmp_path, (
        "```{r}\n"
        "#| label: fig-a\n"
        "#| fig-cap: \"The plane. On the website it can be rotated.\"\n"
        "plot(x)\n"
        "# On the website, it turns.\n"
        "```\n\n"
        "```{ojs}\n"
        "//| fig-cap: |\n"
        "//|   The plane.\n"
        "//|   On the website, it turns.\n"
        "//| fig-alt: On the website, a plane.\n"
        "```\n")) == [3, 11]


def test_only_the_format_rule_reads_a_chunk_caption(tmp_path):
    assert chunk_lines(tmp_path, (
        "```{r}\n#| fig-cap: This page shows a plane.\n```\n")) == []


def test_a_marker_before_the_chunk_or_on_the_line_allows_its_caption(tmp_path):
    cap = "#| fig-cap: \"On the website, drag it.\""
    marker = "check-self-reference: allow: how to turn it"
    assert chunk_lines(tmp_path, (
        f"<!-- {marker} -->\n\n```{{r}}\n{cap}\n```\n")) == []
    assert chunk_lines(tmp_path, f"```{{r}}\n{cap} # {marker}\n```\n") == []
    # The marker covers one chunk, not the next.
    assert chunk_lines(tmp_path, (
        f"<!-- {marker} -->\n```{{r}}\n{cap}\n```\n"
        f"\n```{{r}}\n{cap}\n```\n")) == [7]


@pytest.mark.parametrize("extra, code, level", [
    ("", 0, "::warning "),
    ("\nThis page shows it.\n", 1, "::error "),
])
def test_the_format_rule_never_fails_the_run(
        tmp_path, monkeypatch, capsys, extra, code, level):
    init_repo(tmp_path, "On the website, it turns.\n" + extra)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SRF_WHOLE_TREE", "true")
    monkeypatch.setenv("SRF_FAIL", "true")
    assert srf.main() == code
    out = capsys.readouterr().out
    assert "::warning file=page.qmd,line=5::" in out
    assert level in out


def test_not_counted_places(tmp_path):
    body = (
        "```\nThis exercise shows a fence.\n```\n\n"
        "<!-- This exercise shows a comment. -->\n\n"
        "<!--\nThis exercise shows a long comment.\n-->\n\n"
        "This exercise shows an exempt line. <!-- check-self-reference: allow -->\n"
    )
    assert flagged(tmp_path, body) == []


def test_front_matter_is_skipped(tmp_path):
    path = tmp_path / "page.qmd"
    path.write_text('---\ntitle: "This chapter covers x"\n---\n\nPlain.\n')
    assert srf.scan_file(str(path)) == []


def test_line_numbers_are_reported(tmp_path):
    assert flagged(tmp_path, "Plain.\n\nThis chapter covers x.\n") == [7]


# -- diff scoping --------------------------------------------------------------

def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def init_repo(tmp_path, body):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow
    git(tmp_path, "config", "user.name", "T")
    (tmp_path / "page.qmd").write_text(f'---\ntitle: "T"\n---\n\n{body}')
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")


def test_only_added_lines_are_reported(tmp_path, monkeypatch):
    init_repo(tmp_path, "This chapter covers what already exists.\n")
    page = tmp_path / "page.qmd"
    page.write_text(page.read_text() + "\nThis exercise shows the new one.\n")
    git(tmp_path, "commit", "-q", "-am", "add")
    monkeypatch.chdir(tmp_path)
    report = srf.run_check("HEAD^1", ["*.qmd"], [], False)
    assert [f.line for f in report.findings] == [7]
    whole = srf.run_check("", ["*.qmd"], [], True)
    assert [f.line for f in whole.findings] == [5, 7]


def test_no_base_skips(tmp_path, monkeypatch):
    init_repo(tmp_path, "This chapter covers what already exists.\n")
    monkeypatch.chdir(tmp_path)
    report = srf.run_check("", ["*.qmd"], [], False)
    assert report.skipped and not report.findings


def input_default(text, name):
    """The ``default:`` of the input ``name`` in an action or workflow file."""
    match = re.search(
        rf"^( +){name}:\n(?:\1 +.*\n)*?\1 +default: *'?([^'\n]*)'?$",
        text, re.MULTILINE)
    assert match, f"no default for input {name}"
    return match.group(2)


def test_defaults_agree_across_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-self-reference.yml").read_text()
    assert "SRF_FAIL: ${{ inputs.fail }}" in action
    assert "SRF_GLOBS: ${{ inputs.globs }}" in action
    assert srf._DEFAULT_FAIL is True
    assert srf.DEFAULT_GLOBS == "*.qmd"
    for text in (action, workflow):
        assert input_default(text, "fail") == "true"
        assert input_default(text, "globs") == srf.DEFAULT_GLOBS
        assert input_default(text, "whole-tree") == "false"
        assert input_default(text, "page-mentions") == "false"
    assert "SRF_PAGE_MENTIONS: ${{ inputs.page-mentions }}" in action
    assert "page-mentions: ${{ inputs.page-mentions }}" in workflow


# -- page mentions (opt-in, gha#2707) ----------------------------------------

def mentions(tmp_path, sentence, on=True):
    path = tmp_path / "page.qmd"
    path.write_text(sentence + "\n")
    return [(f.line, f.warn_only) for f in srf.scan_file(str(path), on)]


@pytest.mark.parametrize("sentence", [
    # The mcs#489 cases.
    "The page also follows the notes' order.",
    "The page adapts only the content listed here.",
    "Everything on this page is new.",
    "The proofs on this page use induction.",
    "- The chapter lists the axioms.",
    "It is finite. The section then defines a graph.",
    "In this section, $n$ is even.",
    "Every graph in this chapter is finite.",
])
def test_page_mentions_are_warnings_only_when_asked(tmp_path, sentence):
    assert mentions(tmp_path, sentence) == [(1, True)]
    assert mentions(tmp_path, sentence, on=False) == []


@pytest.mark.parametrize("sentence", [
    "The section on graphs is long.",
    "The solution uses induction.",
    "The page is new.",
    "The pages of the book are numbered.",
    "The cross section contains the point.",
    "Read the page, which lists the axioms.",
    "The code `on this page` is a span.",
    "Everything on this page is new. <!-- check-self-reference: allow -->",
])
def test_other_pages_pass(tmp_path, sentence):
    assert mentions(tmp_path, sentence) == []


def test_a_line_is_not_reported_twice(tmp_path):
    assert mentions(tmp_path, "This page shows that every graph in this chapter is finite.") == [(1, False)]


def test_main_reads_the_page_mentions_flag(tmp_path, monkeypatch, capsys):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "a.qmd").write_text("Everything on this page is new.\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SRF_WHOLE_TREE", "true")
    monkeypatch.delenv("SRF_PAGE_MENTIONS", raising=False)
    assert srf.main() == 0
    assert "::" not in capsys.readouterr().out
    monkeypatch.setenv("SRF_PAGE_MENTIONS", "true")
    assert srf.main() == 0
    assert "::warning file=a.qmd,line=1::'on this page'" in capsys.readouterr().out
