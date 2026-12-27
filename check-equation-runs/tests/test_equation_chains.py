r"""Unit tests for the chain rule of check-equation-runs (gha#1037).

The flagged cases open with the counter-examples of psw's "One equals sign
per line": the least squares display, the inline mean, and the row of an
aligned display.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_equation_runs", _DIR / "check-equation-runs.py"
)
assert _spec is not None and _spec.loader is not None
cer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cer)


def hits(text):
    return [(c.line, c.count) for c in cer.scan_chains(text.split("\n"))]


@pytest.mark.parametrize("text, expected", [
    (r"$$\est{\mcoef} = \amin_{\mcoef} \normFsq{A} = \amin_{\mcoef} \sumto{\colidx}{m} b$$", [(1, 2)]),
    (r"The mean is $\bar{x} = \frac{6}{3} = 2$.", [(1, 2)]),
    (r"Test $H_0\colon \beta_1 = \beta_2 = \cdots = \beta_p = 0$.", [(1, 4)]),
    ("$$\n\\begin{aligned}\na &= b \\\\\n&= c = d\n\\end{aligned}\n$$", [(4, 2)]),
    ("$$\n\\ba\nf(x) &= g(x) = h(x)\n\\ea\n$$ {#eq-x}", [(3, 2)]),
    ("$$\na\n= b\n= c\n$$", [(3, 2)]),
    ("> \u274c $a = b = c$", [(1, 2)]),
    ("Here $a\n= b = c$ wraps.", [(2, 2)]),
    ("Fitted: $\\hat{y} = 2 \\times 3 = `r y`$.", [(1, 2)]),
])
def test_a_chain_is_flagged(text, expected):
    assert hits(text) == expected


@pytest.mark.parametrize("text", [
    r"$a = b$ and $c = d$",
    r"$x = 1, \quad y = 2$",
    r"$a = b \implies c = d$",
    r"$A[i] = 1 \text{ and } A[j] = 2$",
    r"$\bar{x} = \frac{1}{n} \sum_{i=1}^{n} x_i$",
    r"$\Pr(X = x) = \pi$",
    r"$\Pr\left(X = x\right) = \pi$",
    r"$s_n \eqdef \sumin a_i = b$",
    r"$a := b = c$",
    r"$a \ne b = c$",
    "$$\n\\begin{aligned}\na &= b \\\\\n&= c\n\\end{aligned}\n$$",
    "$$f(x) = \\begin{cases} 1 & x = 0 \\\\ 0 & x \\ne 0 \\end{cases}$$",
    "$$\na &= b && c = 0\n$$",
    "Write `$a = b = c$` in a code span.",
    "```\n$a = b = c$\n```",
    "<!-- $a = b = c$ -->",
    "---\ntitle: $a = b = c$\n---\n",
    "It costs $5 = five = many, or $6.",
])
def test_not_a_chain(text):
    assert hits(text) == []


@pytest.mark.parametrize("text", [
    "$a = b = c$ <!-- check-equation-runs: allow: a quoted answer -->",
    "<!-- check-equation-runs: allow: a quoted answer -->\n$a = b = c$",
    "<!-- check-equation-runs: allow: a quoted answer -->\n$$\n\\ba\na &= b = c\n\\ea\n$$",
])
def test_an_allow_comment_exempts_the_chain(text):
    assert hits(text) == []


def test_an_allow_comment_needs_a_reason():
    assert hits("$a = b = c$ <!-- check-equation-runs: allow: -->") == [(1, 2)]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",  # phi-allow
                        *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    (tmp_path / "a.qmd").write_text("Old: $a = b = c$.\n", encoding="utf-8")
    git("add", "a.qmd")
    git("commit", "-q", "-m", "base")
    (tmp_path / "a.qmd").write_text("Old: $a = b = c$.\n\nNew: $d = e = f$.\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    for name in ("CER_FAIL", "CER_CHAINS", "CER_WHOLE_TREE", "CER_GLOBS", "CER_PATHS_IGNORE",
                 "CER_MIN_EQUATIONS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CER_BASE_REF", "HEAD")
    return tmp_path


def test_main_warns_about_an_added_chain_only(repo, capsys):
    assert cer.main() == 0
    out = capsys.readouterr().out
    assert "::warning file=a.qmd,line=3::2 equals signs on one row" in out
    assert "line=1::" not in out


@pytest.mark.parametrize("chains, fail, code, level", [
    ("fail", "true", 1, "::error"),
    ("fail", "false", 0, "::warning"),
    ("off", "true", 0, None),
    ("loud", "true", 2, "::error::CER_CHAINS"),
])
def test_main_reads_chains(repo, monkeypatch, capsys, chains, fail, code, level):
    monkeypatch.setenv("CER_CHAINS", chains)
    monkeypatch.setenv("CER_FAIL", fail)
    assert cer.main() == code
    out = capsys.readouterr().out
    assert level in out if level else "::" not in out


def test_the_default_agrees_between_script_action_and_workflow():
    assert cer.DEFAULT_CHAINS == "warn"
    workflow = _DIR.parent / ".github" / "workflows" / "check-equation-runs.yml"
    for path in (_DIR / "action.yml", workflow):
        text = path.read_text(encoding="utf-8")
        assert "default: 'warn'" in text.split("chains:")[1].split("fail:\n")[0]
    assert "CER_CHAINS: ${{ inputs.chains }}" in (_DIR / "action.yml").read_text(encoding="utf-8")
    assert "chains: ${{ inputs.chains }}" in workflow.read_text(encoding="utf-8")
