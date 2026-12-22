"""Unit tests for check-nested-python-calls.

Covers the nested forms (the lds#3952 line among them), the forms that are not
nested, the chunks read, the allow comment, the scope, main()'s exit codes
under the CNP_ prefix, and the defaults the action, the reusable workflow, and
the script must agree on. The diff model is the shared engine in
check-write-idiom, which has its own tests.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_nested_python_calls", _DIR / "check-nested-python-calls.py"
)
assert _spec is not None and _spec.loader is not None
cnp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cnp)

LDS3952 = "fits[1] = np.polyval(np.polyfit(x, y, 1), x)"


def page(code: str, fence: str = "```{python}") -> str:
    return f"{fence}\n{code}\n```\n"


def found(text: str, keep=None):
    return [(f.line, f.outer, f.inner) for f in cnp.scan_file(text.split("\n"), keep)[0]]


@pytest.mark.parametrize("code,outer,inner", [
    (LDS3952, "np.polyval", "np.polyfit"),
    ("fig.update_layout(scene=dict(aspectmode='cube'))", "fig.update_layout", "dict"),
    ("f(*g(x))", "f", "g"),
    ("f(**g(x))", "f", "g"),
    ("df.query('a > 1').agg(np.mean(x))", "agg", "np.mean"),
    ("%matplotlib inline\nf(g(x))", "f", "g"),
    ("ok = (a\n      != b)\nf(g(x))", "f", "g"),
    ("s = ('%d'\n     % n)\nf(g(x))", "f", "g"),
    ("board.panel(1).display(g(x))", "display", "g"),
    ("def h(x):\n    return f(g(x))", "f", "g"),
])
def test_a_call_passed_to_a_call_is_flagged(code, outer, inner):
    line = 2 + code.count("\n")
    assert found(page(code)) == [(line, outer, inner)]


def test_each_level_of_nesting_is_named():
    assert found(page("f(g(h(x)))")) == [(2, "f", "g"), (2, "g", "h")]


@pytest.mark.parametrize("code", [
    "y = g(x)\nf(y)",
    "df.query('a > 1').groupby('b').mean()",
    "print(round(x, 2))",
    "display(df.head())",
    "f(a + g(x))",
    "f(g(x)[0])",
    "f([g(v) for v in x])",
    "f(f'{g(x)}')",
    "f([1, 2], {'a': 1}, (3, 4))",
    "# f(g(x))",
    "f('g(x)')",
    "f(g(x)",
    "p9.ggplot(d, p9.aes(x='a'))",
    "d.select(pl.col('a').alias('b'), pl.lit(1))",
])
def test_these_forms_pass(code):
    assert found(page(code)) == []


def test_a_call_nested_inside_a_printed_call_is_still_flagged():
    assert found(page("print(round(np.mean(x), 2))")) == [(2, "round", "np.mean")]


@pytest.mark.parametrize("fence", ["```python", "```{.python}", "```{r}", "```{{python}}"])
def test_a_fence_that_is_not_a_python_chunk_is_not_read(fence):
    assert found(page("f(g(x))", fence)) == []


def test_a_chunk_shown_inside_a_longer_fence_is_not_read():
    assert found("````markdown\n" + page("f(g(x))") + "````\n") == []


def test_a_line_of_inline_code_does_not_open_a_fence():
    assert found("```x``` is inline code.\n\n" + page("f(g(x))")) == [(4, "f", "g")]


def test_an_indented_chunk_with_options_is_read():
    text = "- item\n\n  ```{python}\n  #| echo: false\n  f(g(x))\n  ```\n"
    assert found(text) == [(5, "f", "g")]


def test_a_chunk_that_does_not_parse_leaves_the_others_read():
    assert found(page("f(g(x)") + page("f(g(x))")) == [(5, "f", "g")]


def test_the_allow_comment_needs_a_reason():
    comment = "# check-nested-python-calls: allow: the outer call reads it lazily"
    assert found(page(f"f(g(x))  {comment}")) == []
    assert found(page(f"{comment}\nf(g(x))")) == []
    assert found(page(f"{comment}\nf(\n    a,\n    g(x),\n)")) == []
    assert found(page(f"f(\n    a,\n    g(x),\n)  {comment}")) == []
    assert len(found(page(f"{comment}\ny = 1\nf(g(x))"))) == 1
    assert len(found(page("f(g(x))  # check-nested-python-calls: allow:"))) == 1


def test_scope_is_the_outer_opening_and_the_inner_call():
    text = page("f(\n    a,\n    g(\n        x\n    ),\n    b,\n)")
    assert [n for n in range(1, 10) if found(text, {n})] == [2, 4, 5, 6]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "page.qmd").write_text(page("x = 1"))
    (tmp_path / "old.qmd").write_text(page(LDS3952))
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    for key in ("GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE"):
        monkeypatch.delenv("CNP_" + key, raising=False)
    monkeypatch.setenv("CNP_BASE_REF", "HEAD")
    return tmp_path


def test_an_added_nested_call_fails(repo, monkeypatch, capsys):
    (repo / "old.qmd").write_text(page(LDS3952) + "\nNew prose.\n")
    (repo / "page.qmd").write_text(page("x = 1\n" + LDS3952.replace("fits", "coef")))
    assert cnp.main() == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=3::'np.polyfit(...)' is passed straight" in out
    assert "old.qmd" not in out
    monkeypatch.setenv("CNP_FAIL", "false")
    assert cnp.main() == 0
    assert "::warning file=page.qmd,line=3::" in capsys.readouterr().out


def test_no_base_skips_under_its_own_name(repo, monkeypatch, capsys):
    monkeypatch.setenv("CNP_BASE_REF", "")
    assert cnp.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the nested-python-calls check")


def test_whole_tree_reads_the_default_globs(repo, monkeypatch, capsys):
    monkeypatch.setenv("CNP_WHOLE_TREE", "true")
    assert cnp.main() == 1
    assert "file=old.qmd,line=2" in capsys.readouterr().out


def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-nested-python-calls.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{cnp.DEFAULT_GLOBS}'" in text
    assert cnp._DEFAULT_FAIL is True
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: 'true'", action)
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CNP_{var}:" in action
