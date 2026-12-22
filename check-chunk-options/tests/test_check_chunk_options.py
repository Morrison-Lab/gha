"""Unit tests for check-chunk-options.

Covers the options knitr or Quarto drops (the lds#2920 chunk among them), the
chunks they read in full, the fences that are not chunks, the allow comment,
the chunk-wide scope, main()'s exit codes under the CCO_ prefix, and the
defaults the action, the reusable workflow, and the script must agree on. The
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
    "check_chunk_options", _DIR / "check-chunk-options.py"
)
assert _spec is not None and _spec.loader is not None
cco = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cco)

LDS2920 = """```{r}
#| fig-width: 6.5
# nolint start
#| fig-height: 3.5
plot(1:3)
# nolint end
```
"""


def lines_found(text):
    return [f.line for f in cco.scan_file(text.split("\n"))[0]]


@pytest.mark.parametrize("text, line", [
    (LDS2920, 4),
    ("```{python}\n#| echo: false\nx = 1\n#| label: fig-x\n```", 4),
    ("```{julia}\n#| echo: false\n\n#| eval: false\nx = 1;\n```", 4),
    ("```{r, echo=FALSE}\nx <- 1\n#| fig-cap: A\n```", 3),
    ("1.  Item\n\n    ```{r}\n    x <- 1\n    #| echo: false\n    ```", 5),
    ("```{ojs}\n//| echo: false\nx = 1\n//| label: a\n```", 4),
    ("```{mermaid}\nflowchart LR\n%%| fig-cap: A\n```", 3),
    ("```{racket}\n(define x 1)\n#| echo: false\n```", 3),
    ("```{sql}\nselect 1\n--| echo: false\n```", 3),
    ("<!--\n```{r}\nx <- 1\n#| echo: false\n```\n-->", 4),
    ("~~~{r}\nx <- 1\n#| echo: false\n~~~", 3),
])
def test_dropped_option_is_flagged(text, line):
    assert lines_found(text) == [line]


@pytest.mark.parametrize("text", [
    "```{r}\n#| label: fig-a\n#| fig-cap: A\n#| fig-alt: B\nplot(1)\n```",
    "```{r}\n#| fig-alt: |\n#|   Two lines\n#|   of text.\nplot(1)\n```",
    "```{python}\nx = 1\n# a comment\n```",
    "````{{r}}\nx <- 1\n#| echo: false\n````",
    "```{=html}\n<p></p>\n#| not an option\n```",
    "```r\nx <- 1\n#| echo: false\n```",
    "```{.r}\nx <- 1\n#| echo: false\n```",
    "````markdown\n```{r}\nx <- 1\n#| echo: false\n```\n````",
    "```{r}\nx <- 1\n```\n\n```{r}\n#| echo: false\ny <- 2\n```",
    "```{racket}\n(define x 1)\n#| a block\ncomment |#\n```",
    "```{python}\nx = 1\n%%| echo: false\n//| echo: false\n```",
    "x <- 1\n#| echo: false",
])
def test_other_text_passes(text):
    assert lines_found(text) == []


def test_allow_comment_needs_a_reason():
    chunk = "```{r}\nx <- 1\n%s\n#| echo: false\n```"
    assert lines_found(chunk % "# check-chunk-options: allow: shows a mistake") == []
    assert lines_found(chunk % "# check-chunk-options: allow") == [4]
    assert lines_found(chunk % "# check-chunk-options: allow:") == [4]


def test_message_names_the_option_and_the_fix():
    message = cco.format_message(cco.scan_file(LDS2920.split("\n"))[0][0])
    assert "'#| fig-height: 3.5'" in message
    assert "Move it into the unbroken block" in message


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    (tmp_path / "page.qmd").write_text(LDS2920.replace("# nolint start\n", ""))
    (tmp_path / "old.qmd").write_text(LDS2920)
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    for key in ("GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE"):
        monkeypatch.delenv("CCO_" + key, raising=False)
    monkeypatch.setenv("CCO_BASE_REF", "HEAD")
    return tmp_path


def test_a_comment_added_over_an_old_option_fails(repo, monkeypatch, capsys):
    (repo / "page.qmd").write_text(LDS2920)
    assert cco.main() == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=4::" in out
    assert "old.qmd" not in out
    monkeypatch.setenv("CCO_FAIL", "false")
    assert cco.main() == 0
    assert "::warning file=page.qmd,line=4::" in capsys.readouterr().out


def test_an_edit_outside_the_chunk_does_not_report_it(repo, capsys):
    (repo / "old.qmd").write_text(LDS2920 + "\nNew prose.\n")
    assert cco.main() == 0
    assert "No chunk option sits below" in capsys.readouterr().out


def test_an_edit_after_the_option_does_not_report_it(repo):
    (repo / "old.qmd").write_text(LDS2920.replace("plot(1:3)", "plot(1:4)"))
    assert cco.main() == 0


def test_no_base_skips_under_its_own_name(repo, monkeypatch, capsys):
    monkeypatch.setenv("CCO_BASE_REF", "")
    assert cco.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the chunk-options check")


def test_whole_tree_reads_the_default_globs(repo, monkeypatch, capsys):
    monkeypatch.setenv("CCO_WHOLE_TREE", "true")
    assert cco.main() == 1
    assert "file=old.qmd,line=4" in capsys.readouterr().out


def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-chunk-options.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{cco.DEFAULT_GLOBS}'" in text
    assert cco._DEFAULT_FAIL is True
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: 'true'", action)
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CCO_{var}:" in action
