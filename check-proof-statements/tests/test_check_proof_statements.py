r"""Unit tests for check-proof-statements.

Covers the hidden-proof rule (wrapper forms, includes, the touched-file scope),
the nested-proof rule,
the statement-reasoning rule (what counts, what passes, the proof boundary),
the page-wide notation rule,
masking, the allow comment, main()'s exit codes under the CPS_ prefix, and the
defaults the action, the reusable workflow and the script must agree on. The
diff model is the shared engine in check-write-idiom, which has its own tests.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_proof_statements", _DIR / "check-proof-statements.py"
)
assert _spec is not None and _spec.loader is not None
cps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cps)

# The theorem file of Morrison-Lab/mds#534 as pushed in commit 073a459: the
# statement carries "so ..." clauses and the proof is hidden from the slides.
MDS_534 = """\
:::{#thm-second-derivative-test}
#### Second derivative test

Let $c$ be a [flat point](#def-flat-point) of $f$,
where the [second derivative](calculus-derivatives.qmd#def-second-derivative) $f''(c)$ is defined.

- If $f''(c) > 0$, then $f(x) > f(c)$ for every $x \\ne c$ in some [open interval](sets.qmd#def-open-interval) around $c$,
  so $c$ is a [local minimizer](algebra.qmd#def-local-minimizer).
- If $f''(c) < 0$, then $f(x) < f(c)$ for every $x \\ne c$ in some open interval around $c$,
  so $f$ is largest at $c$ among the points near $c$.

:::

{{< slidebreak >}}

::: {.content-hidden when-format="revealjs"}

::: proof

Suppose $f''(c) > 0$.
Because $f'(c) = 0$, the [derivative](calculus-derivatives.qmd#def-derivative) of $f'$ at $c$ is

$$f''(c) = \\lim_{x \\to c} \\frac{f'(x)}{x - c}.$$

Hence $f' < 0$ to the left of $c$ and $f' > 0$ to the right of $c$,
so $f$ is decreasing to the left of $c$ and increasing to the right of $c$.

:::

:::
"""


def scan(text: str, keep=None):
    """[(line, rule, phrase)] for a document given as one string."""
    hits, _ = cps.scan_file(text.split("\n"), keep)
    return [(h.line, h.rule, h.phrase) for h in hits]


HIDDEN = '::: {.content-hidden when-format="revealjs"}'


# -- hidden proofs -----------------------------------------------------------

def test_mds_534_theorem_is_flagged_for_both_rules():
    assert scan(MDS_534) == [
        (8, "statement", "so"),
        (10, "statement", "so"),
        (18, "proof", "proof"),
    ]


@pytest.mark.parametrize("wrapper", [
    '::: {.content-hidden when-format="revealjs"}',
    "::: {.content-hidden when-format='revealjs'}",
    '::: {.content-hidden when-format="revealjs pdf"}',
    '::: {.content-visible unless-format="revealjs"}',
    '::::: {.content-hidden when-format="revealjs"}',
])
def test_hidden_wrapper_forms(wrapper):
    colons = wrapper.split()[0]
    text = f"{wrapper}\n\n::: proof\nBy cases.\n:::\n\n{colons}\n"
    assert scan(text) == [(3, "proof", "proof")]


@pytest.mark.parametrize("opening", [
    "::: proof",
    "::: {.proof}",
    "::: {#prf-main}",
    "::: {#prf-main .proof}",
])
def test_proof_div_spellings(opening):
    text = f"{HIDDEN}\n{opening}\nBy cases.\n:::\n:::\n"
    assert scan(text) == [(2, "proof", "proof")]


def test_include_of_a_proof_subfile_in_a_hidden_wrapper_is_flagged():
    text = f"{HIDDEN}\n{{{{< include _prf-main.qmd >}}}}\n:::\n"
    assert scan(text) == [(2, "proof", "proof")]


def test_include_of_another_subfile_in_a_hidden_wrapper_passes():
    text = f"{HIDDEN}\n{{{{< include _exm-main.qmd >}}}}\n:::\n"
    assert scan(text) == []


def test_proof_with_the_hidden_class_on_the_same_div_is_flagged():
    text = '::: {.proof .content-hidden when-format="revealjs"}\nBy cases.\n:::\n'
    assert scan(text) == [(1, "proof", "proof")]


@pytest.mark.parametrize("text", [
    "::: proof\nBy cases.\n:::\n",
    '::: {.content-hidden when-format="pdf"}\n::: proof\nBy cases.\n:::\n:::\n',
    '::: {.content-hidden when-format="html"}\n::: proof\nx\n:::\n:::\n',
    '::: {.content-visible when-format="revealjs"}\n::: proof\nx\n:::\n:::\n',
    '::: {.content-visible unless-format="pdf"}\n::: proof\nx\n:::\n:::\n',
])
def test_shown_proofs_pass(text):
    assert scan(text) == []


def test_proof_after_a_closed_hidden_wrapper_passes():
    text = f"{HIDDEN}\nHidden note.\n:::\n\n::: proof\nBy cases.\n:::\n"
    assert scan(text) == []


def test_hidden_remark_without_a_proof_passes():
    assert scan(f"{HIDDEN}\n::: {{#rem-x}}\nA remark.\n:::\n:::\n") == []


def test_hidden_proof_is_reported_when_the_file_is_touched_elsewhere():
    text = f"Intro line.\n{HIDDEN}\n::: proof\nx\n:::\n:::\n"
    assert scan(text, keep={1}) == [(3, "proof", "proof")]


def test_hidden_proof_is_not_reported_in_an_untouched_file():
    text = f"Intro line.\n{HIDDEN}\n::: proof\nx\n:::\n:::\n"
    assert scan(text, keep=set()) == []


# -- proofs nested in their theorem ------------------------------------------

# The lemma of Morrison-Lab/rme as it stood from 2023 to 2026-12-29 (gha#3181).
RME_LEMMA = """\
:::::{#lem-joint-prob-same-var}

#### Joint probability of a variable with itself

$$\\p(T=t, T\\ge t) = \\p(T=t)$$

::::::{.proof}
By the subset property.
::::::
:::::
"""


def test_rme_nested_lemma_proof_is_flagged():
    assert scan(RME_LEMMA) == [(7, "nested", "lem-joint-prob-same-var")]


@pytest.mark.parametrize("opening", ["#thm-a", "#lem-a", "#cor-a", "#prp-a"])
def test_a_proof_nested_in_any_result_div_is_flagged(opening):
    text = f"::: {{{opening}}}\nIt holds.\n\n::: proof\nBy cases.\n:::\n:::\n"
    assert scan(text) == [(4, "nested", opening[1:])]


def test_a_proof_nested_through_another_div_is_flagged():
    text = "::: {#thm-a}\n::: notes\n::: proof\nBy cases.\n:::\n:::\n:::\n"
    assert scan(text) == [(3, "nested", "thm-a")]


def test_an_include_of_a_proof_subfile_in_a_theorem_is_flagged():
    text = "::: {#thm-a}\nIt holds.\n{{< include _prf-a.qmd >}}\n:::\n"
    assert scan(text) == [(3, "nested", "thm-a")]


def test_a_hidden_nested_proof_is_flagged_for_both_rules():
    text = f"::: {{#thm-a}}\n{HIDDEN}\n::: proof\nBy cases.\n:::\n:::\n:::\n"
    assert scan(text) == [(3, "proof", "proof"), (3, "nested", "thm-a")]


@pytest.mark.parametrize("text", [
    "::: {#thm-a}\nIt holds.\n:::\n\n::: proof\nBy cases.\n:::\n",
    "::: {#exm-a}\nLet $x = 1$.\n\n::: proof\nBy cases.\n:::\n:::\n",
    "::: {#thm-a}\nIt holds.\n:::\n\n{{< include _prf-a.qmd >}}\n",
    "::: {#thm-a .proof}\nIt holds.\n:::\n",
    "::: {#thm-a}\n{{< include proof-methods/_def-a.qmd >}}\n:::\n",
])
def test_proofs_outside_a_result_div_pass(text):
    assert scan(text) == []


def test_a_nested_proof_is_reported_only_when_the_file_is_touched():
    assert scan(RME_LEMMA, keep={5}) == [(7, "nested", "lem-joint-prob-same-var")]
    assert scan(RME_LEMMA, keep=set()) == []


def test_allow_comment_silences_a_nested_proof():
    allow = "<!-- check-proof-statements: allow: reason -->"
    text = f"::: {{#thm-a}}\nIt holds.\n{allow}\n::: proof\nBy cases.\n:::\n:::\n"
    assert scan(text) == []


def test_nested_message_names_the_fix_and_the_source():
    message = cps.format_message(cps.Finding(1, "nested", "proof"))
    assert "before its proof" in message and "gha#3181" in message


# -- reasoning in a theorem statement ----------------------------------------

@pytest.mark.parametrize("word", ["so", "because", "hence", "therefore", "thus", "since"])
def test_reasoning_words_are_flagged_in_a_statement(word):
    text = f"::: {{#thm-a}}\nThe sum is finite, {word} the mean exists.\n:::\n"
    assert scan(text) == [(2, "statement", word)]


@pytest.mark.parametrize("phrase", [
    "without loss of generality", "Without loss of generality", "moreover", "furthermore"])
def test_asides_are_flagged_in_a_statement(phrase):
    text = f"::: {{#thm-a}}\n{phrase.capitalize()}, assume $x > 0$.\n:::\n"
    assert scan(text) == [(2, "statement", phrase.lower())]


def test_an_aside_in_the_proof_is_not_a_statement():
    text = "::: {#thm-a}\nLet $x > 0$.\n\n::: {.proof}\nMoreover, $x$ is finite.\n:::\n:::\n"
    assert scan(text) == [(4, "nested", "thm-a")]


@pytest.mark.parametrize("opening", ["#lem-a", "#cor-a", "#prp-a", "#thm-a"])
def test_every_theorem_type_is_a_statement(opening):
    text = f"::: {{{opening}}}\nIt holds, so it works.\n:::\n"
    assert scan(text) == [(2, "statement", "so")]


@pytest.mark.parametrize("line", [
    "Choose $\\delta$ so that the bound holds.",
    "A so-called flat point is a zero of $f'$.",
    "Let $f$ be continuous.",
    "The estimator is unbiased and the interval is also valid.",
    "Sodium is a solution of $a + b$.",
    "The variance is finite if $x$ is bounded.",
])
def test_statement_wording_that_passes(line):
    assert scan(f"::: {{#thm-a}}\n{line}\n:::\n") == []


def test_words_in_math_are_not_read():
    text = "::: {#thm-a}\nIf $a \\text{ so } b$ then\n\n$$x = y \\text{ because } z$$\n\nholds.\n:::\n"
    assert scan(text) == []


def test_multiline_display_math_is_not_read():
    text = "::: {#thm-a}\n$$\nx = y\n\\text{because } z\n$$\nholds.\n:::\n"
    assert scan(text) == []


def test_the_proof_inside_the_theorem_div_is_not_a_statement():
    text = "::: {#thm-a}\nIt holds.\n\n::: proof\nIt holds, because $x$.\n:::\n:::\n"
    assert scan(text) == [(4, "nested", "thm-a")]


def test_statement_resumes_after_a_nested_proof_closes():
    text = ("::: {#thm-a}\nIt holds.\n\n::: proof\nBecause $x$.\n:::\n\n"
            "Also it works, so done.\n:::\n")
    assert scan(text) == [(4, "nested", "thm-a"), (8, "statement", "so")]


def test_a_sibling_proof_div_is_not_a_statement():
    text = "::: {#thm-a}\nIt holds.\n:::\n\n::: proof\nIt holds, because $x$.\n:::\n"
    assert scan(text) == []


def test_other_divs_and_prose_are_not_statements():
    text = ("::: {#exm-a}\nSo it works, because $x$.\n:::\n\n"
            "::: {#def-a}\nA set is closed since it holds.\n:::\n\n"
            "Hence done.\n")
    assert scan(text) == []


def test_heading_in_a_statement_is_not_read():
    assert scan("::: {#thm-a}\n#### Since the limit exists\n\nIt holds.\n:::\n") == []


def test_statement_findings_are_limited_to_added_lines():
    text = "::: {#thm-a}\nOne, so two.\nThree, so four.\n:::\n"
    assert scan(text, keep={3}) == [(3, "statement", "so")]
    assert scan(text, keep=set()) == []


# -- masking and the allow comment -------------------------------------------

def test_code_fence_comment_and_front_matter_are_skipped():
    text = ("---\ntitle: so\n---\n"
            "::: {#thm-a}\n```\nso because\n```\n<!-- so hence -->\n"
            "`so` holds.\n:::\n")
    assert scan(text) == []


def test_allow_comment_on_the_line_or_the_line_before():
    allow = "<!-- check-proof-statements: allow -->"
    assert scan(f"::: {{#thm-a}}\nIt holds, so done. {allow}\n:::\n") == []
    assert scan(f"::: {{#thm-a}}\n{allow}\nIt holds, so done.\n:::\n") == []
    assert scan(f"{HIDDEN}\n{allow}\n::: proof\nx\n:::\n:::\n") == []


def test_allow_comment_on_a_div_line_keeps_the_div_state_balanced():
    allow = "<!-- check-proof-statements: allow -->"
    text = f"::: {{#thm-a}} {allow}\nIt holds.\n:::\n\nHence done.\n"
    assert scan(text) == []


def test_messages_name_the_fix_and_the_source():
    proof = cps.format_message(cps.Finding(1, "proof", "proof"))
    statement = cps.format_message(cps.Finding(1, "statement", "so"))
    assert "Show every proof on slides" in proof and "psw#426" in proof
    assert '"so"' in statement and "proof" in statement and "psw#426" in statement


# -- notation for the whole page inside a proof --------------------------------

# The proof of `lem-joint-prob-same-var` in Morrison-Lab/rme, as it stood
# from rme#1263 (2026-10-12) to rme#2050 (gha#3182).
RME_NOTATION = """\
::: {#lem-joint-prob-same-var}
It holds.
:::

::: proof
In this chapter, the comma notation $\\p(A, B)$ means the joint probability $\\Pr(A \\cap B)$.
:::
"""


def test_rme_notation_in_a_proof_is_flagged():
    assert scan(RME_NOTATION) == [(6, "notation", "in this chapter")]


@pytest.mark.parametrize("line", [
    "Throughout this section, $\\mu$ is the mean.",
    "On this page, $n$ is the number of patients.",
    "For the rest of this chapter, let $x$ be positive.",
    "In the rest of the page, $x$ is positive.",
    "From here on, $x$ is positive.",
    "The comma notation $\\p(A, B)$ means the joint probability.",
])
def test_page_wide_notation_is_flagged(line):
    assert [h[1] for h in scan(f"::: proof\n{line}\n:::\n")] == ["notation"]


@pytest.mark.parametrize("line", [
    "Let $n$ be the number of patients.",
    "In this proof, $n$ is the number of patients.",
    "and take either sign $\\pm$ throughout.",
    "In the notation of @def-element, every $x$ is in $A$.",
    "In the notation of Rudin, $f$ denotes the map.",
    "By the argument in the section on limits, $x$ is positive.",
    "The claim follows as shown in the notes of @lem-b.",
    "Denote the mean by $\\mu$.",
    "The set $S$ lists $x$ in [roster notation](#def-roster-notation).",
    "See the [means](on-this-page.qmd#in-this-chapter).",
    "$\\text{in this chapter}$",
])
def test_notation_for_the_proof_alone_passes(line):
    assert scan(f"::: proof\n{line}\n:::\n") == []


def test_page_wide_notation_outside_a_proof_passes():
    line = "In this chapter, $\\mu$ is the mean."
    assert scan(f"{line}\n\n::: {{#thm-a}}\n{line}\n:::\n") == []


def test_page_wide_notation_is_limited_to_added_lines():
    assert scan(RME_NOTATION, keep={2}) == []
    assert scan(RME_NOTATION, keep={6}) == [(6, "notation", "in this chapter")]


def test_notation_message_names_the_fix_and_the_source():
    message = cps.format_message(cps.Finding(6, "notation", "in this chapter"))
    assert "before the result" in message
    assert "in this chapter" in message
    assert "gha#3182" in message


# -- main(): the shared engine under this check's prefix and wording ---------

def _repo(tmp_path):
    """A git repo with one commit; returns its path and a git runner."""
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    (tmp_path / "README.md").write_text("base\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    return tmp_path, git


def _main_env(monkeypatch, repo, **extra):
    monkeypatch.chdir(repo)
    for key in ("CPS_BASE_REF", "CPS_GLOBS", "CPS_PATHS_IGNORE", "CPS_FAIL",
                "CPS_WHOLE_TREE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CPS_BASE_REF", "HEAD")
    for key, value in extra.items():
        monkeypatch.setenv(key, value)


def test_main_fails_by_default_and_warns_when_fail_is_off(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "thm.qmd").write_text(MDS_534)
    git("add", "-A")
    _main_env(monkeypatch, repo)
    assert cps.main() == 1
    assert "::error file=thm.qmd,line=18::" in capsys.readouterr().out
    monkeypatch.setenv("CPS_FAIL", "false")
    assert cps.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=thm.qmd,line=8::" in out
    assert "::warning file=thm.qmd,line=10::" in out
    assert "::warning file=thm.qmd,line=18::Show every proof on slides" in out


def test_main_flags_a_hidden_proof_in_a_file_only_touched_elsewhere(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    page = repo / "thm.qmd"
    page.write_text(f"Intro.\n{HIDDEN}\n::: proof\nx\n:::\n:::\n")
    git("add", "-A")
    git("commit", "-q", "-m", "page")
    page.write_text(f"Intro, edited.\n{HIDDEN}\n::: proof\nx\n:::\n:::\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CPS_FAIL="true")
    assert cps.main() == 1
    assert "::error file=thm.qmd,line=3::" in capsys.readouterr().out


def test_main_does_not_sweep_an_untouched_file(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "old.qmd").write_text(MDS_534)
    git("add", "-A")
    git("commit", "-q", "-m", "old")
    (repo / "new.qmd").write_text("::: {#thm-b}\nIt holds.\n:::\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CPS_FAIL="true")
    assert cps.main() == 0
    assert "No hidden or nested proof" in capsys.readouterr().out


def test_main_ignores_a_statement_line_the_diff_did_not_add(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    page = repo / "thm.qmd"
    page.write_text("::: {#thm-a}\nOne, so two.\nThree.\n:::\n")
    git("add", "-A")
    git("commit", "-q", "-m", "page")
    page.write_text("::: {#thm-a}\nOne, so two.\nThree, edited.\n:::\n")
    git("add", "-A")
    _main_env(monkeypatch, repo, CPS_FAIL="true")
    assert cps.main() == 0


APART = "::: {#thm-a}\nIt holds.\n:::\n\n::: proof\nBy cases.\n:::\n"
NESTED = "::: {#thm-a}\nIt holds.\n\n::: proof\nBy cases.\n:::\n:::\n"


def _run_after(tmp_path, monkeypatch, capsys, before, after):
    """main()'s exit code and output for a branch that turns files ``before`` into ``after``."""
    repo, git = _repo(tmp_path)
    for name, text in before.items():
        (repo / name).write_text(text)
    git("add", "-A")
    git("commit", "-q", "-m", "before")
    for name in before:
        (repo / name).unlink()
    for name, text in after.items():
        (repo / name).write_text(text)
    git("add", "-A")
    _main_env(monkeypatch, repo)
    return cps.main(), capsys.readouterr().out


@pytest.mark.parametrize("after, line", [
    (NESTED, 4),                       # the closing fence moved past the proof
    (APART.replace(":::\n", "", 1), 4),  # the closing fence was deleted
])
def test_main_flags_a_nesting_made_without_an_added_line(tmp_path, monkeypatch, capsys, after, line):
    code, out = _run_after(tmp_path, monkeypatch, capsys, {"a.qmd": APART}, {"a.qmd": after})
    assert code == 1
    assert f"::error file=a.qmd,line={line}::Close the theorem" in out


def test_main_flags_a_nesting_that_moves_into_another_file(tmp_path, monkeypatch, capsys):
    code, out = _run_after(tmp_path, monkeypatch, capsys,
                           {"old.qmd": NESTED + "Old text.\n" * 9, "new.qmd": "Intro.\n"},
                           {"old.qmd": "Old text.\n" * 9, "new.qmd": "Intro.\n" + NESTED})
    assert code == 1
    assert "::error file=new.qmd,line=5::" in out


@pytest.mark.parametrize("before, after", [
    # Only another line goes: the nesting was there before.
    ({"a.qmd": "Intro.\n" + NESTED}, {"a.qmd": NESTED}),
    # A rename, with and without a deleted line.
    ({"a.qmd": NESTED}, {"b.qmd": NESTED}),
    ({"a.qmd": "Intro.\n" + NESTED}, {"b.qmd": NESTED}),
])
def test_main_passes_a_nesting_the_base_already_had(tmp_path, monkeypatch, capsys, before, after):
    code, out = _run_after(tmp_path, monkeypatch, capsys, before, after)
    assert code == 0, out


def test_main_reports_only_the_new_one_of_two_nestings(tmp_path, monkeypatch, capsys):
    other = NESTED.replace("thm-a", "thm-b")
    code, out = _run_after(tmp_path, monkeypatch, capsys,
                           {"a.qmd": other + APART}, {"a.qmd": other + NESTED})
    assert code == 1
    assert out.count("::error") == 1
    assert "line=11::" in out


def test_main_without_base_skips_under_its_own_name(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "thm.qmd").write_text(MDS_534)
    git("add", "-A")
    _main_env(monkeypatch, repo, CPS_FAIL="true", CPS_BASE_REF="")
    assert cps.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the proof-statements check")


def test_other_prefixes_are_not_read(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "thm.qmd").write_text(MDS_534)
    git("add", "-A")
    _main_env(monkeypatch, repo, CPS_FAIL="false")
    monkeypatch.setenv("CAW_FAIL", "true")
    monkeypatch.setenv("CWI_FAIL", "true")
    assert cps.main() == 0


# -- the action, the workflow and the script agree ---------------------------

def test_defaults_agree_across_action_workflow_and_script():
    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github/workflows/check-proof-statements.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{cps.DEFAULT_GLOBS}'" in text
    assert cps._DEFAULT_FAIL is True
    assert "default: 'true'" in action
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)


def test_action_passes_every_input_to_the_script_under_the_cps_prefix():
    action = (_DIR / "action.yml").read_text()
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CPS_{var}:" in action


# -- review findings (gha#1355) ----------------------------------------------

@pytest.mark.parametrize("wrapper", [
    '::: {when-format="revealjs" .content-hidden}',
    "::: {.content-hidden when-format=revealjs}",
    '::: {.content-hidden when-format="html, revealjs"}',
    '::: {unless-format="revealjs" .content-visible}',
])
def test_hidden_wrapper_attribute_order_and_quoting(wrapper):
    assert scan(f"{wrapper}\n::: proof\nx\n:::\n:::\n") == [(2, "proof", "proof")]


def test_a_word_in_a_quoted_attribute_is_not_a_class():
    text = '::: {#thm-a title="a proof of concept"}\nSo x holds.\n:::\n'
    assert scan(text) == [(2, "statement", "so")]
    hidden = f'{HIDDEN}\n::: {{.callout title="proof"}}\nx\n:::\n:::\n'
    assert scan(hidden) == []


@pytest.mark.parametrize("line", [
    "See [the set](sets.qmd#def-so-called-x) for details.",
    "See [y](#def-since-a).",
    "See <https://so.example.com/since>.",
    "See https://so.example.com/since for details.",
    "By @eq-hence-x the bound holds.",
    "The bound holds. {#sec-since}",
])
def test_links_urls_and_references_are_not_prose(line):
    assert scan(f"::: {{#thm-a}}\n{line}\n:::\n") == []


def test_prose_next_to_a_link_is_still_read():
    text = "::: {#thm-a}\nSee [the set](sets.qmd#def-x), so it holds.\n:::\n"
    assert scan(text) == [(2, "statement", "so")]


def test_display_math_closed_mid_line_hands_the_rest_back_to_prose():
    text = "::: {#thm-a}\n$$\nx = y\n$$ hence z.\n:::\n"
    assert scan(text) == [(4, "statement", "hence")]


def test_inline_display_pair_then_standalone_pair():
    text = "::: {#thm-a}\nLet $$ x = y $$\n$$\nz\n$$ hence w.\n:::\n"
    assert scan(text) == [(5, "statement", "hence")]


def test_main_finds_files_under_mnemonic_prefix_and_quoted_paths(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "ch").mkdir()
    page = f"{HIDDEN}\n::: proof\nx\n:::\n:::\n"
    (repo / "ch" / 'q"u.qmd').write_text(page)
    (repo / "plain.qmd").write_text(page)
    git("add", "-A")
    _main_env(monkeypatch, repo, CPS_FAIL="false")
    for key, value in (("GIT_CONFIG_COUNT", "1"),
                       ("GIT_CONFIG_KEY_0", "diff.mnemonicPrefix"),
                       ("GIT_CONFIG_VALUE_0", "true")):
        monkeypatch.setenv(key, value)
    assert cps.main() == 0
    out = capsys.readouterr().out
    assert "across 2 file(s)" in out
    assert "::warning file=plain.qmd,line=2::" in out
    assert 'file=ch/q"u.qmd,line=2::' in out


def test_proof_class_prefix_is_a_proof():
    assert scan(f"{HIDDEN}\n::: {{.proof-sketch}}\nx\n:::\n:::\n") == [(2, "proof", "proof")]
