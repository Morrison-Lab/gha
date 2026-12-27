"""Unit tests for check-back-references.

Covers what counts as a claim about earlier work, what counts as a link, what
is masked, the allow comment, diff scoping, and the exit codes.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_back_references", _DIR / "check-back-references.py")
assert _spec is not None and _spec.loader is not None
cbr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cbr)

SHOWED = "We showed earlier that the estimator is unbiased."


def lines_found(text, touched=None):
    return [f.line for f in cbr.check_file("p.qmd", text.split("\n"), touched)]


@pytest.mark.parametrize("text", [
    # The sentence behind psw's rule (Morrison-Lab/lds#2356).
    "Everything in this lecture is built on a linear (strictly, affine) classifier "
    "these notes have already fit.",
    SHOWED,
    "We have shown that the loss is convex.",
    "We've also seen this loss.",
    "We already know the slope.",
    "We have already found the minimum.",
    "You already computed this mean.",
    "You fit this model by least squares earlier.",
    "This chapter has already defined the loss.",
    "As we saw, the loss is convex.",
    "As shown earlier, the loss is convex.",
    "Use the previously defined loss.",
    "Apply the update rule derived earlier.",
    "Use the `Auto` data frame from the previous exercises.",
    "Both earlier examples use this basis.",
    "The last lecture ended with trees.",
    "We fit this model before.",
    "We saw this loss before, in another form.",
    "As noted before, the loss is convex.",
    "We defined the loss earlier in the course.",
    "If you need the data from the previous exercise, load it.",
    "If the loss is convex, as we saw, it has one minimum.",
    "Now that we have shown this, the rest follows.",
    "If $x > 0$, we have shown the bound.",
    "We fit this model earlier using least squares.",
    "We proved earlier a bound on the loss.",
    "We showed this before (in another form).",
    "As before, the training error has no interval.",
    "The activation $g$ is elementwise as before.",
    # Homework and exam items named by position (csci201g#452).
    "Use the result of the preceding problem to finish.",
    "As in the earlier question, find the sum.",
    "Reuse the exercise just before this one.",
    "Use the exercise right before this one again.",
    "Apply the problem above to this list.",
    "Do the question before.",
])
def test_claim_without_a_link_is_flagged(text):
    assert lines_found(text) == [1]


@pytest.mark.parametrize("text", [
    # A link, a citation, a cross-reference, or an address.
    "We showed earlier that the estimator is unbiased (@thm-unbiased).",
    "We [showed earlier](bias.qmd#thm-unbiased) that the estimator is unbiased.",
    "We showed earlier that the estimator is unbiased [@key, Section 2].",
    "We showed earlier that the estimator is unbiased, in @{thm-unbiased}.",
    "We showed earlier, at https://example.org/a, that it is unbiased.",
    "We showed earlier, in \\eqref{eq-unbiased}, that it is unbiased.",
    # Words that say nothing about the notes.
    "The curve is already close to 0.",
    "The boundary has already moved past them.",
    "Each row counts the number of earlier charges.",
    "To ensure we have found a maximum, check the second derivative.",
    "When a step uses a fact proved earlier, cite it.",
    "Name the earlier result in the proof.",
    "The columns are as close to dependent as before.",
    "This is the same answer as before, not a rival one.",
    # "Before" that opens a clause, and "earlier" that describes a noun.
    "We fit the scaler before splitting the data.",
    "As described before the split, scale the data.",
    "We used an earlier version.",
    "We used an earlier, slower version.",
    "We found the earlier.",
    "We found that earlier stopping helps.",
    # A condition claims nothing.
    "Suppose we have fit a model.",
    "The bound holds provided we have shown convexity.",
    "Once we have computed the loss, take its gradient.",
    "If you have already computed the loss, reuse it.",
    "This is the last chapter of the book.",
    "Each unit sums the outputs of the previous unit.",
    "Use the code from the exercise just before this one, @exr-a.",
    "Answer the question before moving on.",
    "The problem above all is speed.",
    # Not prose.
    "`We showed earlier` is a phrase.",
    "```r\n# as we saw\n```",
    "# As we saw",
    "> " + SHOWED,
    'Avoid "as we saw" in a proof.',
    "<!-- As we saw, it is convex. -->",
    "\u274c " + SHOWED,
])
def test_other_sentences_pass(text):
    assert lines_found(text) == []


def test_a_link_in_code_or_a_comment_does_not_count():
    assert lines_found(SHOWED[:-1] + " with `@decorator`.") == [1]
    assert lines_found(SHOWED[:-1] + " <!-- @thm-x -->.") == [1]
    assert lines_found(SHOWED[:-1] + " (write to a@b).") == [1]


def test_a_link_in_the_next_sentence_does_not_count():
    assert lines_found(SHOWED + " See @thm-unbiased.") == [1]


def test_one_finding_per_sentence_on_the_claims_line():
    text = "The mean is linear.\nAs we saw, the\nprevious exercise\nused it.\n" + SHOWED
    assert lines_found(text) == [2, 5]


def test_a_linked_copy_of_the_words_does_not_take_the_line():
    text = "As we saw in @thm-a, it is convex.\nIt is smooth.\nAs we saw, it has a minimum."
    assert lines_found(text) == [3]


def test_a_claim_across_a_line_break_is_found():
    assert lines_found("Here is a fact.\nIt holds, as\nwe saw, for each $n$.") == [2]


def test_allow_comment_needs_a_reason():
    assert lines_found(SHOWED + " <!-- back-reference-ok: a spoken aside -->") == []
    assert lines_found(SHOWED + "\n<!-- back-reference-ok: a spoken aside -->") == []
    assert lines_found(SHOWED + " <!-- back-reference-ok: -->") == [1]
    assert lines_found(SHOWED + "\n\n<!-- back-reference-ok: another paragraph -->") == [1]


def test_only_touched_paragraphs_are_checked():
    text = SHOWED + "\nIt is short.\n\n" + SHOWED
    assert lines_found(text, {2}) == [1]
    assert lines_found(text, {4}) == [4]
    assert lines_found(text, {3}) == []


def git(repo, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],  # phi-allow
        cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("BASE_REF", "GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE"):
        monkeypatch.delenv("CBKR_" + name, raising=False)
    git(tmp_path, "init", "-q")
    (tmp_path / "p.qmd").write_text(SHOWED + "\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_an_old_claim_passes_and_a_new_one_warns(repo, monkeypatch, capsys):
    monkeypatch.setenv("CBKR_BASE_REF", "HEAD")
    assert cbr.main() == 0
    assert "No touched sentence" in capsys.readouterr().out
    (repo / "p.qmd").write_text(SHOWED + "\n\nAs we saw, it is convex.\n")
    assert cbr.main() == 0
    assert "::warning file=p.qmd,line=3::back-reference with no link" in capsys.readouterr().out
    monkeypatch.setenv("CBKR_FAIL", "true")
    assert cbr.main() == 1
    assert "::error file=p.qmd,line=3::" in capsys.readouterr().out


def test_no_base_skips_and_whole_tree_scans(repo, monkeypatch, capsys):
    monkeypatch.setenv("CBKR_FAIL", "true")
    assert cbr.main() == 0
    assert "Skipping the back-references check" in capsys.readouterr().out
    monkeypatch.setenv("CBKR_BASE_REF", "no-such-ref")
    assert cbr.main() == 0
    assert "::warning::Skipping" in capsys.readouterr().out
    monkeypatch.setenv("CBKR_WHOLE_TREE", "true")
    assert cbr.main() == 1
    monkeypatch.setenv("CBKR_GLOBS", "*.md")
    assert cbr.main() == 0
    monkeypatch.delenv("CBKR_GLOBS")
    monkeypatch.setenv("CBKR_PATHS_IGNORE", "p.qmd")
    assert cbr.main() == 0


def test_defaults_agree_across_action_workflow_and_script():
    root = _DIR.parent
    for path in (_DIR / "action.yml",
                 root / ".github" / "workflows" / "check-back-references.yml"):
        text = path.read_text()
        for name, default in (("globs", cbr.DEFAULT_GLOBS),
                              ("fail", str(cbr._DEFAULT_FAIL).lower())):
            block = re.search(rf"^ +{name}:\n(?: +.*\n)*? +default: (.*)$", text, re.M)
            assert block, (path, name)
            assert block.group(1).strip("'") == default, (path, name)
