"""Tests for check-python-qmd-chunks.py; they need Ruff."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SCRIPT = HERE.parent / "check-python-qmd-chunks.py"
CLEAN = "# T\n\n```{python}\n#| echo: true\nimport math\n\nx = math.pi\nx\n```\n\nProse.\n\n```{python}\ny = x + 1;\n```\n"
BAD = "# T\n\n```{python}\nz = 1\nif z == None:\n    pass\n```\n\n```{python}\nf = lambda: 1\n```\n"


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@e.org", *args],  # phi-allow
                   check=True, capture_output=True)


def run(repo, *, python=sys.executable, **settings):
    """The exit status and output of the check, with CPQ_ settings by short name."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("CPQ_")}
    env.update({f"CPQ_{k}": v for k, v in settings.items()})
    done = subprocess.run([*python.split(), str(SCRIPT)], cwd=repo, env=env,
                          capture_output=True, text=True, check=False)
    return done.returncode, done.stdout + done.stderr


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "README.md").write_text("x\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def write(repo, text, name="page.qmd"):
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")


def whole(repo, text, **settings):
    write(repo, text)
    return run(repo, WHOLE_TREE="true", **settings)


def test_a_clean_page_passes(repo):
    assert whole(repo, CLEAN)[0] == 0


def test_findings_are_reported_at_qmd_lines(repo):
    code, out = whole(repo, BAD)
    assert code == 1
    assert "::error file=page.qmd,line=5::E711" in out and "line=10::E731" in out


@pytest.mark.parametrize("text", [
    "::: {.callout-note}\n  ```{python}\n  x = 1\n  if x == None:\n      pass\n  ```\n:::\n",
    BAD.replace("pass\n```\n", "pass\n````\n", 1),
])
def test_indented_chunks_and_longer_closing_fences(repo, text):
    out = whole(repo, text)[1]
    assert "E711" in out and "invalid-syntax" not in out


def test_other_languages_are_ignored(repo):
    code, out = whole(repo, "```{r}\nx <- 1\n```\n\n```python\nif x == None: pass\n```\n")
    assert code == 0 and "0 file(s)" in out


def test_a_long_chunk_option_is_not_a_long_line(repo):
    option = "#| fig-cap: " + "a-long-caption-" * 8
    assert whole(repo, f"```{{python}}\n{option}\nx = 1\n```\n")[0] == 0
    assert "line=2::E501" in whole(repo, f"```{{python}}\n# {option}\nx = 1\n```\n")[1]


def test_only_added_lines_are_reported(repo):
    write(repo, BAD, "old.qmd")
    write(repo, BAD, "\u00e9t\u00e9 two.qmd")
    git(repo, "commit", "-qm", "pages")
    write(repo, BAD + "\n```{python}\ny = 1\n```\n", "old.qmd")
    assert run(repo, BASE_REF="HEAD")[0] == 0
    write(repo, BAD + "\n```{python}\ng = lambda: 2\n```\n", "\u00e9t\u00e9 two.qmd")
    code, out = run(repo, BASE_REF="HEAD")
    assert code == 1 and "E711" not in out
    assert re.findall(r"file=(.*),line=(\d+)", out) == [("\u00e9t\u00e9 two.qmd", "14")]


def test_a_line_that_lost_its_indent_is_judged(repo):
    page = "```{python}\ndef f(x):\n    y = x\n    return y\n\n\nf(1)\n```\n"
    write(repo, page)
    git(repo, "commit", "-qm", "page")
    write(repo, page.replace("    return y", "return y"))
    git(repo, "commit", "-qm", "dedent")
    code, out = run(repo, BASE_REF="HEAD~1")
    assert code == 1 and "F706" in out


def test_a_moved_line_is_not_new(repo):
    write(repo, BAD)
    git(repo, "commit", "-qm", "page")
    write(repo, BAD.replace("# T\n\n", "# T\n\nNew prose.\n\n"), "moved.qmd")
    git(repo, "rm", "-q", "--cached", "page.qmd")
    (repo / "page.qmd").unlink()
    assert run(repo, BASE_REF="HEAD")[0] == 0


@pytest.mark.parametrize("base", ["", "no-such-ref"])
def test_it_skips_without_a_base(repo, base):
    write(repo, BAD)
    code, out = run(repo, BASE_REF=base)
    assert code == 0 and "Skipping" in out


def test_fail_off_warns_and_ignored_paths_are_skipped(repo):
    code, out = whole(repo, BAD, FAIL="false")
    assert code == 0 and "::warning file=page.qmd,line=5" in out
    assert run(repo, WHOLE_TREE="true", PATHS_IGNORE="page.qmd")[0] == 0


def test_the_repository_configuration_wins(repo):
    write(repo, '[lint]\nselect = ["E731"]\n', "ruff.toml")
    out = whole(repo, BAD)[1]
    assert "E731" in out and "E711" not in out


@pytest.mark.parametrize("settings, message", [
    ({"CONFIG": "missing.toml"}, "'missing.toml' not found"),
    ({"CONFIG": "broken.toml"}, "could not run"),
])
def test_a_bad_configuration_stops_the_check(repo, settings, message):
    write(repo, "line-length = [\n", "broken.toml")
    code, out = whole(repo, BAD, FAIL="false", **settings)
    assert code == 2 and message in out


def test_a_missing_configuration_stops_a_run_with_no_base(repo):
    assert run(repo, BASE_REF="", CONFIG="missing.toml")[0] == 2


def test_missing_ruff_stops_the_check(repo):
    # -I -S hides the installed packages, and an empty PATH the ruff command.
    write(repo, BAD)
    env = {"CPQ_WHOLE_TREE": "true", "CPQ_FAIL": "false", "PATH": str(repo / "bin")}
    (repo / "bin").mkdir()
    (repo / "bin" / "git").symlink_to(subprocess.check_output(["which", "git"], text=True).strip())
    done = subprocess.run([sys.executable, "-I", "-S", str(SCRIPT)], cwd=repo, env=env,
                          capture_output=True, text=True, check=False)
    assert done.returncode == 2 and "Ruff is not installed" in done.stdout


def test_declared_defaults_agree():
    script = SCRIPT.read_text(encoding="utf-8")
    action = (HERE.parent / "action.yml").read_text(encoding="utf-8")
    workflow = (ROOT / ".github/workflows/check-python-qmd-chunks.yml").read_text(encoding="utf-8")
    for name, value in (("globs", "'*.qmd'"), ("config", "'ruff.toml'"), ("fail", "true")):
        for text in (action, workflow):
            block = re.search(rf"^ +{name}:\n(?:.*\n)*? +default: (.*)$", text, re.M)
            assert block and block.group(1).strip("'") == value.strip("'"), name
    shared = (ROOT / "check-common/rufflint.py").read_text(encoding="utf-8")
    assert 'DEFAULT_GLOBS = "*.qmd"' in script and 'DEFAULT_CONFIG = "ruff.toml"' in shared
