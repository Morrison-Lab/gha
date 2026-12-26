r"""Unit tests for check-results-in-remarks.

Fixtures: a remark that holds a result (flagged), a remark that holds only
commentary (not flagged), and a remark with the opt-out comment (not flagged);
plus diff scoping, other div kinds, and main()'s exit codes.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_results_in_remarks", _DIR / "check-results-in-remarks.py")
assert _spec is not None and _spec.loader is not None
rr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rr)

RESULT = """\
::: {#rem-log-rarity}
The surprisal equals the log of the rarity, for every outcome:

$$
-\\log p(x) = \\log \\frac{1}{p(x)}
$$
:::
"""

COMMENTARY = """\
::: {#rem-log-rarity}
This is why the logarithm appears in the definition.
Compare the display in @eq-surprisal with the entropy.

$$
-\\log p(x)
$$
:::
"""

OPTED_OUT = RESULT.replace(
    "{#rem-log-rarity}\n",
    "{#rem-log-rarity}\n<!-- check-results-in-remarks: allow -->\n")


def run(text: str, touched=None):
    return rr.check_file("a.qmd", text.split("\n"), touched)


def test_remark_with_a_result_is_flagged():
    findings = run(RESULT)
    assert len(findings) == 1
    assert "#rem-log-rarity" in findings[0].message
    assert findings[0].line == 1


def test_remark_with_only_commentary_is_not_flagged():
    assert run(COMMENTARY) == []


def test_opt_out_comment_exempts_the_remark():
    assert run(OPTED_OUT) == []


# mds#1052's rem-ftc-part1-weaker-condition, which stated Rudin's Theorem 6.20.
HYPOTHESIS_CONCLUSION = """\
::: {#rem-weaker}
Continuity on the whole interval is sufficient, but not necessary.
More generally, let $g$ be integrable on $[a, b]$,
and let $G$ be its accumulation function.
Then $G$ is differentiable at every point where $g$ is continuous.
:::
"""


@pytest.mark.parametrize("text", [
    HYPOTHESIS_CONCLUSION,
    "::: {#rem-a}\nSuppose $x > 0$. Then $f(x) > 0$.\n:::\n",
    "::: {#rem-a}\nWe assume the samples are independent. Then the average is unbiased.\n:::\n",
    "::: {#rem-a}\nLet $x$ be real.\nThen\n\n$$\nx^2 \\ge 0\n$$\n:::\n",
    "::: {#rem-a}\n**Let** $x$ be real.\n\n*Then* $x^2$ is nonnegative.\n:::\n",
    "::: {#rem-a}\n- Let $x$ be real.\n- Then $x^2$ is nonnegative.\n:::\n",
    "::: {#rem-a}\nNow let $g$ be \"integrable.\" Then $G$ is continuous.\n:::\n",
])
def test_hypothesis_then_conclusion_is_flagged_without_a_claim_word(text):
    findings = [f for f in run(text) if not f.warn_only]
    assert len(findings) == 1
    assert "hypothesis" in findings[0].message


@pytest.mark.parametrize("text", [
    # a conclusion with no hypothesis, in the order of a procedure
    "::: {#rem-a}\nSort the values. Then take the middle one.\n:::\n",
    # the hypothesis comes after
    "::: {#rem-a}\nThen the page moves on. Let us compare the two.\n:::\n",
    # a lowercase "then" does not open a sentence
    "::: {#rem-a}\nLet the reader sort first and then compare.\n:::\n",
    # "let" and "then" in ordinary prose
    "::: {#rem-a}\nLet's compare the two. Then we move on.\n:::\n",
    "::: {#rem-a}\nLet us look at an example. Then we return.\n:::\n",
    "::: {#rem-a}\nLet me explain. Then the page goes on.\n:::\n",
    "::: {#rem-a}\nLet $x$ be real. Then again, it need not be.\n:::\n",
    # a line break in the middle of a sentence opens no clause
    "::: {#rem-a}\nMost textbooks\nassume independence.\nThen they estimate the variance.\n:::\n",
    # code is not prose
    "::: {#rem-a}\n```r\n# Let x be 1.\n# Then print it.\n```\n:::\n",
])
def test_no_hypothesis_then_conclusion_is_not_flagged(text):
    assert run(text) == []


def test_opt_out_exempts_a_hypothesis_and_conclusion():
    text = HYPOTHESIS_CONCLUSION.replace(
        "#rem-weaker}\n", "#rem-weaker}\n<!-- check-results-in-remarks: allow: cites a later theorem -->\n")
    assert run(text) == []


def test_claim_without_a_display_is_not_flagged():
    assert run("::: {#rem-a}\nThe bound always holds for every x.\n:::\n") == []


@pytest.mark.parametrize("claim", [
    "equals", "is at least", "is at most", "never exceeds", "exactly when",
    "if and only if", "for all x", "holds", "satisfies",
])
def test_each_claim_word_is_flagged(claim):
    text = f"::: {{#rem-a}}\nThe value {claim} one.\n\n$$\nx = 1\n$$\n:::\n"
    assert len(run(text)) == 1


def test_only_remarks_are_read():
    text = RESULT.replace("#rem-log-rarity", "#thm-log-rarity")
    assert run(text) == []


def test_claim_inside_the_display_does_not_count():
    text = "::: {#rem-a}\nSee the display.\n\n$$\n\\text{for all } x\n$$\n:::\n"
    assert run(text) == []


def test_code_fence_in_a_remark_is_skipped():
    text = ("::: {#rem-a}\nSee the code.\n\n```r\n# it holds\n```\n\n"
            "$$\nx = 1\n$$\n:::\n")
    assert run(text) == []


def test_only_touched_remarks_are_checked():
    assert run(RESULT, touched={99}) == []
    assert len(run(RESULT, touched={3})) == 1


def remark(body: str, ident: str = "rem-a") -> str:
    return f"::: {{#{ident}}}\n\n#### A title\n\n{body}\n:::\n"


ONE_POINT = [
    "One paragraph,\non two lines.",
    "The loss is\n\n$$\nx\n\ny\n$$ {#eq-loss}\n\nwhere $x$ is the error.",
    "The loss is\n\n\\begin{align}\nx\n\\end{align}\n\nand it is convex.",
    "It has two parts:\n\n- One.\n\n- Two.\n\n1. Three.\n\n(@lst) Four.",
    "Points:\n\n- a\n\n  More about a.\n\n- b\n\n  More about b.\n\n  And more.",
    "Steps:\n\n1. a\n\n   More about a.\n\n(b) c\n\n\tMore about c.",
    "One:\n\n    code\n\n    more code",
    "One:\n\n+---+\n| a |\n+---+",
    "See the code.\n\n```{r}\nx\n\n# Comment\ny\n```",
    "Text.\n\n<!-- A note.\n\nAnother note. -->",
    "Text.\n\n::: {.notes}\nSay this.\n\nThen this.\n:::",
    "Text.\n\n| a |\n|---|\n| 1 |\n\n: Words {#tbl-a}",
    "Text.\n\n![A plot](a.png){#fig-a}\n\n> Quoted.\n\n{{< include _more.qmd >}}\n\n[^1]: A footnote.\n\n---",
    "One.\n\nTwo.\n\n<!-- one-point-remark-ok: both are the same warning -->",
]


@pytest.mark.parametrize("body", ONE_POINT)
def test_a_remark_with_one_paragraph_passes(body):
    assert run(remark(body)) == []


@pytest.mark.parametrize("body, count", [
    ("One.\n\nTwo.", 2),
    ("One.\n\n**Two** is bold.\n\n`three()` is code.", 3),
    ("One.\n\n[Two](a.qmd) is a link.", 2),
    ("The loss is\n\n$$x$$\n\nThis is a second point.", 2),
    ("One.\n\n$$x$$\nThis follows its display.", 2),
    ("One.\n\n- A list.\n\nTwo.", 2),
    ("One.\n\n- A list.\n\n  Its text.\n\nTwo.\n\n  Three.", 3),
    ("One.\n\nA. Smith showed it.", 2),
    ("One.\n\nTwo.\n\n<!-- one-point-remark-ok: -->", 2),
    ("One.\n\nTwo.\n\n<!-- check-results-in-remarks: allow -->", 2),
])
def test_a_remark_with_more_paragraphs_warns(body, count):
    findings = run(remark(body))
    assert [f.warn_only for f in findings] == [True]
    assert f"{count} paragraphs" in findings[0].message


def test_a_source_credit_is_not_counted():
    assert run(remark("One.\n\nTwo.", "rem-source-a")) == []


def test_the_paragraph_rule_never_fails_the_run(tmp_path, monkeypatch, capsys):
    page = tmp_path / "a.qmd"
    page.write_text(remark("One.\n\nTwo."), encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RIR_WHOLE_TREE", "true")
    monkeypatch.setenv("RIR_FAIL", "true")
    assert rr.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=a.qmd,line=1::" in out and "::error" not in out
    page.write_text(page.read_text() + "\n" + RESULT, encoding="utf-8")
    assert rr.main() == 1
    out = capsys.readouterr().out
    assert "::warning" in out and "::error" in out


def test_default_is_warn_only():
    assert rr._DEFAULT_FAIL is False


# -- main(): exit codes and annotations ---------------------------------------

def _repo(tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    (tmp_path / "README.md").write_text("base\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    return tmp_path, git


def _env(monkeypatch, repo, **extra):
    monkeypatch.chdir(repo)
    for key in ("RIR_BASE_REF", "RIR_GLOBS", "RIR_PATHS_IGNORE", "RIR_FAIL",
                "RIR_WHOLE_TREE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("RIR_BASE_REF", "HEAD")
    for key, value in extra.items():
        monkeypatch.setenv(key, value)


def test_main_warns_by_default_and_fails_when_asked(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(RESULT)
    git("add", "-A")
    _env(monkeypatch, repo)
    assert rr.main() == 0
    assert "::warning file=page.qmd,line=1::" in capsys.readouterr().out
    monkeypatch.setenv("RIR_FAIL", "true")
    assert rr.main() == 1
    assert "::error file=page.qmd,line=1::" in capsys.readouterr().out


def test_main_passes_commentary(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(COMMENTARY)
    git("add", "-A")
    _env(monkeypatch, repo, RIR_FAIL="true")
    assert rr.main() == 0
    assert "No touched remark states a result or has" in capsys.readouterr().out


def test_main_skips_without_a_base(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(RESULT)
    git("add", "-A")
    _env(monkeypatch, repo, RIR_FAIL="true", RIR_BASE_REF="")
    assert rr.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the results-in-remarks check")


def test_whole_tree_checks_untouched_remarks(tmp_path, monkeypatch, capsys):
    repo, git = _repo(tmp_path)
    (repo / "page.qmd").write_text(RESULT)
    git("add", "-A")
    git("commit", "-q", "-m", "page")
    _env(monkeypatch, repo, RIR_BASE_REF="HEAD")
    assert rr.main() == 0
    assert "No touched remark" in capsys.readouterr().out
    monkeypatch.setenv("RIR_WHOLE_TREE", "true")
    rr.main()
    assert "::warning file=page.qmd" in capsys.readouterr().out


def test_a_name_git_quotes_is_read(tmp_path, monkeypatch, capsys):
    # Without -z, git puts this name in quotation marks (gha#2915).
    name = 'été "a".qmd'
    (tmp_path / name).write_text(RESULT, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RIR_WHOLE_TREE", "true")
    monkeypatch.setenv("RIR_FAIL", "true")
    assert rr.main() == 1
    assert f"::error file={name},line=1::" in capsys.readouterr().out
