"""Unit tests for check-def-commentary (gha#1180).

The regression case is Ezra's sds#444 review comment: commentary ("It is not
the expected squared prediction error.") written inside a ``#def-`` div.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
from pathlib import Path

import subprocess

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_def_commentary", _DIR / "check-def-commentary.py"
)
assert _spec is not None and _spec.loader is not None
dcm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dcm)


def hits(text: str):
    return [(f.line, f.phrase) for f in dcm.scan_definitions(text.split("\n"))]


SDS_444 = """::: {#def-prediction-bias}
## Prediction bias

The **bias** is the expected signed prediction error.

$$
\\text{bias} = E[y - \\hat{y}]
$$

The bias is signed, not squared. It is not the expected squared prediction error.
:::"""


def test_regression_sds_444_sentence_is_flagged():
    assert hits(SDS_444) == [(10, "It is not")]


@pytest.mark.parametrize("phrase", [
    "It is not", "This is not", "That is not", "Note that", "Notice that",
    "Unlike", "Do not confuse", "Don't confuse", "Be careful", "Beware",
    "In contrast", "By contrast", "Intuitively", "Informally", "Historically",
    "Extends", "This extends", "It generalizes", "Just as", "Similarly",
    "Equivalently", "In other words", "For $p = 1$", "For p = 1",
])
def test_each_starter_is_flagged(phrase):
    text = f"::: {{#def-x}}\nA thing is a thing. {phrase} the other thing.\n:::"
    # The closing dollar sign is not part of the reported phrase.
    assert hits(text) == [(2, phrase.rstrip("$"))]


def test_pds_385_precision_matrix_commentary_is_flagged():
    text = "\n".join([
        "::: {#def-precision-matrix}",
        "The **precision matrix** is the inverse of the variance matrix.",
        "This extends the precision of a random variable to a vector,",
        "just as the precision of a random variable is the reciprocal.",
        "For $p = 1$ it is the reciprocal of the variance.",
        ":::",
    ])
    assert [h[0] for h in hits(text)] == [3, 5]


def test_mid_sentence_extends_is_not_flagged():
    text = "::: {#def-x}\nThe set that extends the base set is closed.\n:::"
    assert hits(text) == []


def test_starter_at_line_start():
    assert hits("::: {#def-x}\nNote that this holds.\n:::") == [(2, "Note that")]


def test_definition_sentence_is_not_flagged():
    assert hits("::: {#def-x}\nThe **bias** is the expected signed error.\n:::") == []


def test_commentary_outside_a_definition_is_fine():
    assert hits("::: {#rem-x}\nIt is not the squared error.\n:::") == []
    assert hits("Note that this is a paragraph.") == []


def test_commentary_in_theorem_is_fine():
    assert hits("::: {#thm-x}\nNote that this holds.\n:::") == []


def test_allow_marker_exempts_the_line():
    text = "::: {#def-x}\nIt is not empty. <!-- check-def-commentary: allow -->\n:::"
    assert hits(text) == []


def test_code_fence_math_and_comment_are_skipped():
    text = "\n".join([
        "::: {#def-x}",
        "```r",
        "Note that this is code",
        "```",
        "$$",
        "Note that this is math",
        "$$",
        "<!-- Note that this is a comment -->",
        ":::",
    ])
    assert hits(text) == []


def test_inline_code_is_ignored():
    assert hits("::: {#def-x}\nUse `Note that` literally.\n:::") == []


def test_nested_non_definition_div_is_not_read():
    text = "::: {#def-x}\nA thing.\n::: {.column}\nNote that this is a column.\n:::\n:::"
    assert hits(text) == []


# The regression case is the note inside the first part of the Fundamental
# Theorem of Calculus in mds#1052, which Ezra asked to unnest (ai-config#7482).
MDS_1052 = """::: {#thm-ftc-part1}
#### Fundamental Theorem of Calculus, Part 1

If $g$ is continuous, then $G' = g$.

::: {.callout-note}
A weaker condition is enough at a single point.
:::
:::"""


def test_regression_mds_1052_nested_note_is_flagged():
    assert dcm.scan_definitions(MDS_1052.split("\n")) == [
        dcm.Finding(6, "callout-note", "thm", "thm-ftc-part1")]


@pytest.mark.parametrize("kind", ["def", "thm", "lem", "cor", "prp", "cnj", "exm"])
@pytest.mark.parametrize("callout", ["note", "warning", "caution", "important"])
def test_each_callout_in_each_statement_div_is_flagged(kind, callout):
    text = f"::: {{#{kind}-x}}\nA.\n::: {{.callout-{callout}}}\nB.\n:::\n:::"
    assert hits(text) == [(3, f"callout-{callout}")]
    name = dcm.HOLDER_NAMES[kind]
    assert name in dcm.format_message(f"callout-{callout}", kind)


def test_callout_under_a_layout_div_in_a_theorem_is_flagged():
    text = "::: {#thm-x}\n:::: {.columns}\n::: {#nte-y .callout-note}\nB.\n:::\n::::\n:::"
    assert hits(text) == [(3, "callout-note")]


@pytest.mark.parametrize("opener", [
    "{#exr-x}", "{#sol-x}", "{#rem-x}", ".proof", "{.solution}", "{.panel-tabset}",
])
def test_callout_in_another_block_is_fine(opener):
    assert hits(f"::: {opener}\n::: {{.callout-note}}\nA hint.\n:::\n:::") == []


@pytest.mark.parametrize("opener", ["{.solution}", "solution", "proof"])
def test_callout_in_a_solution_nested_in_an_example_is_fine(opener):
    text = f"::: {{#exm-x}}\n::: {opener}\n::: {{.callout-note}}\nB.\n:::\n:::\n:::"
    assert hits(text) == []


def test_callout_after_a_theorem_or_a_tip_inside_it_is_fine():
    assert hits("::: {#thm-x}\nA.\n:::\n\n::: {.callout-note}\nB.\n:::") == []
    assert hits("::: {#thm-x}\n::: {.callout-tip}\nB.\n:::\n:::") == []


@pytest.mark.parametrize("credit", [
    '::: {.callout-note collapse="true"}\n#### Source\n\nAdapted from a page.\n:::',
    '::: {.callout-note collapse="true"}\n\n## Source: a course page\n\nAdapted.\n:::',
    '::: {.callout-note title="Source"}\nAdapted from a page.\n:::',
])
def test_the_source_credit_callout_is_fine(credit):
    # ai-config's visible-attributions.md puts this credit inside the item.
    assert hits(f"::: {{#def-a}}\nA term is a word.\n\n{credit}\n:::") == []


@pytest.mark.parametrize("opener, phrase", [
    ("{.callout-note}\n#### Sources of error", "callout-note"),
    ("{.callout-note}\n#### Source code", "callout-note"),
    ('{.callout-note title="Source code"}', "callout-note"),
    ("{.callout-warning}\n#### Source", "callout-warning"),
])
def test_a_callout_that_is_not_the_source_credit_is_flagged(opener, phrase):
    assert hits(f"::: {{#def-a}}\n::: {opener}\nB.\n:::\n:::") == [(2, phrase)]


def test_an_unbraced_callout_class_is_flagged():
    assert hits("::: {#thm-a}\n::: callout-note\nB.\n:::\n:::") == [(2, "callout-note")]


def test_theorem_inside_a_callout_is_fine():
    assert hits("::: {.callout-note}\n::: {#thm-x}\nA.\n:::\n:::") == []


def test_allow_marker_above_a_callout_exempts_it():
    text = ("::: {#thm-x}\n<!-- check-def-commentary: allow -->\n"
            "::: {.callout-note}\nB.\n:::\n:::")
    assert hits(text) == []


def test_a_word_inside_a_sentence_is_not_a_starter():
    assert hits("::: {#def-x}\nThe value is unlike zero.\n:::") == []


def test_parse_diff_scopes_to_added_lines():
    diff = (
        "diff --git a/a.qmd b/a.qmd\n--- a/a.qmd\n+++ b/a.qmd\n"
        "@@ -1,0 +2,1 @@\n+Note that this is new.\n"
    )
    added, deleted = dcm.parse_diff(diff)
    assert added == {"a.qmd": {2: "Note that this is new."}}
    assert deleted == set()


def test_defaults_agree_between_script_and_action():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    assert dcm._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("fail:")[1]
    assert dcm.DEFAULT_GLOBS == "*.qmd"
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-def-commentary.yml").read_text(encoding="utf-8")
    assert "default: true" in workflow.split("fail:")[1]
    assert "default: '*.qmd'" in workflow.split("globs:")[1]


def test_starter_after_bold_markup_is_not_flagged():
    # Known limit: a starter after bold markup is not at a sentence start.
    assert hits("::: {#def-x}\n**Term.** Note that this holds.\n:::") == []


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t",
                    "-c", "user.email=t@t", *args], check=True,
                   stdout=subprocess.DEVNULL)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.qmd").write_text("::: {#def-x}\nA term is a word.\n:::\n")
    _git(tmp_path, "add", "a.qmd")
    _git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_run_check_flags_added_commentary(repo):
    (repo / "a.qmd").write_text(
        "::: {#def-x}\nA term is a word.\nIt is not a phrase.\n:::\n")
    report = dcm.run_check("HEAD", ["*.qmd"], [], False)
    assert [(p, f.line) for p, f in report.findings] == [("a.qmd", 3)]


def test_run_check_flags_an_added_nested_callout_only(repo):
    nested = "::: {#thm-a}\nA.\n::: {.callout-note}\nB.\n:::\n:::\n"
    (repo / "b.qmd").write_text(nested)
    _git(repo, "add", "b.qmd")
    _git(repo, "commit", "-q", "-m", "already merged")
    (repo / "b.qmd").write_text(nested.replace("B.", "C."))
    (repo / "a.qmd").write_text(nested.replace("thm-a", "thm-new"))
    report = dcm.run_check("HEAD", ["*.qmd"], [], False)
    assert [(p, f.line) for p, f in report.findings] == [("a.qmd", 3)]


NOTE = "::: {.callout-note}\nB.\n:::\n"


def _commit(repo, **files):
    for name, text in files.items():
        (repo / f"{name}.qmd").write_text(text)
        _git(repo, "add", f"{name}.qmd")
    _git(repo, "commit", "-q", "-m", "files")


def _found(repo):
    _git(repo, "add", "-A")
    return [(p, f.line) for p, f in dcm.run_check("HEAD", ["*.qmd"], [], False).findings]


def test_moving_a_note_into_a_standing_theorem_is_flagged(repo):
    _commit(repo, b="::: {#thm-b}\nA.\n:::\n\n" + NOTE)
    (repo / "b.qmd").write_text("::: {#thm-b}\nA.\n" + NOTE + ":::\n")
    assert _found(repo) == [("b.qmd", 3)]


def test_a_new_nested_note_is_flagged_when_another_note_is_deleted(repo):
    _commit(repo, old=NOTE + "\nText.\n")
    (repo / "old.qmd").write_text("Text.\n")
    (repo / "new.qmd").write_text("::: {#thm-new}\nA.\n" + NOTE + ":::\n")
    assert _found(repo) == [("new.qmd", 3)]


def test_wrapping_a_standing_note_in_a_theorem_is_flagged(repo):
    _commit(repo, b="Text.\n\n" + NOTE)
    (repo / "b.qmd").write_text("::: {#thm-b}\nText.\n\n" + NOTE + ":::\n")
    assert _found(repo) == [("b.qmd", 4)]


def test_moving_a_theorem_with_its_note_is_exempt(repo):
    block = "::: {#thm-b}\nA.\n" + NOTE + ":::\n"
    _commit(repo, b=block + "\nText.\n", c="Other.\n")
    (repo / "b.qmd").write_text("Text.\n")
    (repo / "c.qmd").write_text("Other.\n\n" + block)
    assert _found(repo) == []


def test_restoring_a_theorem_from_an_ignored_file_is_flagged(repo):
    block = "::: {#thm-b}\nA.\n" + NOTE + ":::\n"
    _commit(repo, outtake=block + "Kept.\n")
    (repo / "outtake.qmd").write_text("Kept.\n")
    (repo / "live.qmd").write_text(block)
    _git(repo, "add", "-A")
    report = dcm.run_check("HEAD", ["*.qmd"], dcm.compile_ignores(["outtake.qmd"]), False)
    assert [(p, f.line) for p, f in report.findings] == [("live.qmd", 3)]


def test_a_second_note_in_the_same_theorem_is_flagged(repo):
    _commit(repo, b="::: {#thm-b}\nA.\n" + NOTE + ":::\n")
    (repo / "b.qmd").write_text("::: {#thm-b}\nA.\n" + NOTE + NOTE + ":::\n")
    assert _found(repo) == [("b.qmd", 6)]


def test_renaming_the_file_of_a_theorem_with_a_note_is_exempt(repo):
    _commit(repo, b="::: {#thm-b}\nA.\n" + NOTE + ":::\n")
    (repo / "b.qmd").rename(repo / "c.qmd")
    (repo / "c.qmd").write_text("New text.\n\n" + (repo / "c.qmd").read_text())
    assert _found(repo) == []


def test_editing_the_theorem_fence_around_a_standing_note_is_exempt(repo):
    _commit(repo, b="::: {#thm-b}\nA.\n" + NOTE + ":::\n")
    (repo / "b.qmd").write_text("::: {#thm-b .column-page}\nA.\n" + NOTE + ":::\n")
    assert _found(repo) == []


def test_run_check_exempts_a_moved_line(repo):
    (repo / "a.qmd").write_text("::: {#def-x}\nIt is not a phrase.\n:::\n")
    _git(repo, "commit", "-q", "-am", "commentary")
    (repo / "a.qmd").write_text(
        "::: {#def-x}\nA term is a word.\nIt is not a phrase.\n:::\n")
    assert dcm.run_check("HEAD", ["*.qmd"], [], False).findings == []


def test_run_check_skips_an_unresolvable_base(repo):
    assert dcm.run_check("no-such-ref", ["*.qmd"], [], False).skipped


def test_run_check_skips_an_empty_base(repo):
    assert dcm.run_check("", ["*.qmd"], [], False).skipped


# Ezra questioned this sentence in lds#4431 (gha#3329).
LDS_4431 = [
    "The **estimated balanced accuracy** of a classifier on $N$ examples,",
    "an estimate of its balanced accuracy,",
    "is its macro-averaged recall on those examples.",
]


def aside_lines(*body, opener="{#def-x}"):
    text = "\n".join([f"::: {opener}", *body, ":::"])
    return [line for line, phrase in hits(text) if phrase == dcm.ASIDE]


def test_regression_lds_4431_aside_is_flagged_where_it_starts():
    assert aside_lines(*LDS_4431) == [3]
    assert aside_lines(" ".join(LDS_4431)) == [2]


@pytest.mark.parametrize("sentence", [
    "The **m** of $x$, a name from physics, is a number.",
    "The **m**, an average, is a number.",
    "The **m**, the average of $x, y$, is a number.",
    "The **ms**, which assume a model, are numbers.",
    "A **m**, who reads the page, has a book.",
    "The **ms**, whose use is rare, have names.",
    "The **m** of [a, b](b.qmd#c), [an average](a.qmd#d) of two, is a number.",
    "The **m** [@a, p. 3; @b], an average, is a number.",
    "The **m** (say, of $x$), an average, is a number.",
    "The **m**, also called the **mean**, an average of $x$, is a number.",
    "In a sample, the **m**, an average, is a number.",
    "The **m**, an average of at least 0.5, is a number.",
    "The **m**, a value, e.g. an average, is a number.",
    # a second name that nothing marks as one
    "The **recall**, the true positive rate, is a fraction.",
])
def test_an_aside_before_the_verb_is_flagged(sentence):
    assert aside_lines(sentence) == [2]


@pytest.mark.parametrize("sentence", [
    # another name or a symbol
    "The **m**, also called the **mean**, is a number.",
    "The **m**, the **mean**, is a number.",
    "The **m**, which some authors call the mean, is a number.",
    "The **m**, a value written $m$, is a number.",
    # a condition, or a symbol alone
    "The **m** of $x$, given data $d$, is a number.",
    "The **m** of $x$, $m$, is a number.",
    "The **m** $f(a, b)$ is a number.",
    # the aside comes after the verb, or belongs to another subject
    "The **m** is a number, a sum, and it is finite.",
    "The **m** is a number whose root, a real number, has a sign.",
    "A test is **weak** if the effect, the ratio of two means, is small.",
    "The **m** is a number. The sum, a total, is another.",
    "An **m** lies far from the rest, which, if kept, has a large effect.",
    "An **m** helps the reader, who, in time, is grateful.",
    # commas inside math, a link target, a citation, or parentheses
    "The **m** $a, the b, is c$ is a number.",
    "The **m** [@a, the b, is] is a number.",
    "The **m** (x, the y, is z) is a number.",
    # no bold term
    "The mean, an average, is a number.",
])
def test_other_first_sentences_have_no_aside(sentence):
    assert aside_lines(sentence) == []


def test_only_the_paragraph_of_the_first_term_is_read():
    term = "The **m** is a number."
    assert aside_lines(term, "", "The **s**, a sum, is a number.") == []
    assert aside_lines("#### The **m**, a mean, is", "", term) == []
    assert aside_lines("The **m**,", "", "a mean, is a number.") == []
    assert aside_lines("Let $x$ be a number.", "", "The **m**, a mean, is $x$.") == [4]


def test_math_over_two_lines_keeps_the_line_count():
    assert aside_lines("The **m** $a +", "b$ of $x$,", "an average,", "is a number.") == [4]


def test_an_aside_does_not_cross_a_display():
    assert aside_lines("The **m**,", "$$", "x", "$$", "a mean, is a number.") == []


def test_an_aside_outside_a_definition_is_fine():
    assert aside_lines(*LDS_4431, opener="{#rem-x}") == []


@pytest.mark.parametrize("marked", [0, 1, 2])
def test_the_allow_marker_on_any_line_of_the_clause_exempts_an_aside(marked):
    lines = list(LDS_4431)
    lines[marked] += " <!-- check-def-commentary: allow: a quotation -->"
    assert aside_lines(*lines) == []


def test_a_marker_outside_the_clause_does_not_exempt_an_aside():
    marker = "It is finite. <!-- check-def-commentary: allow -->"
    assert aside_lines(*LDS_4431, marker) == [3]


def _main(repo, monkeypatch, capsys, text):
    (repo / "a.qmd").write_text(text)
    monkeypatch.setenv("DCM_BASE_REF", "HEAD")
    monkeypatch.setenv("DCM_FAIL", "true")
    return dcm.main(), capsys.readouterr().out


def test_an_aside_warns_and_passes(repo, monkeypatch, capsys):
    text = "\n".join(["::: {#def-x}", *LDS_4431, ":::", ""])
    code, out = _main(repo, monkeypatch, capsys, text)
    assert code == 0
    assert "::warning file=a.qmd,line=3::An aside" in out
    assert "::error" not in out


def test_commentary_beside_an_aside_still_fails(repo, monkeypatch, capsys):
    text = "\n".join(["::: {#def-x}", *LDS_4431, "It is not a sum.", ":::", ""])
    code, out = _main(repo, monkeypatch, capsys, text)
    assert code == 1
    assert "::warning file=a.qmd,line=3::An aside" in out
    assert "::error file=a.qmd,line=5::Commentary" in out
