"""Unit tests for check-ojs-blocks.

Covers the blocks that print ``undefined`` (the lds#2467 cell among them), the
cells that do not, the chunks that are not shown, the allow comment, the
block-wide scope, main()'s exit codes under the COJ_ prefix, and the defaults
the action, the reusable workflow, and the script must agree on. What each
form prints was read from a page rendered with Quarto 1.8.25 in Chromium on
2026-12-22. The diff model is the shared engine in check-write-idiom, which
has its own tests.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_ojs_blocks", _DIR / "check-ojs-blocks.py"
)
assert _spec is not None and _spec.loader is not None
coj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(coj)

# The cell of Morrison-Lab/lds#2467, shortened.
LDS2467 = """```{ojs}
//| echo: false
lqsGrid = {
  const xs = d3.range(-2, 2.01, 0.1)
  return {xs, p: xs.map((x) => 1 / (1 + Math.exp(-x)))}
}
// Redraw both surfaces in place, keeping a rotated camera.
{
  const xs = lqsGrid.xs
  const axis = (t) => ({title: {text: t}})
  const base = {uirevision: "keep", paper_bgcolor: "#fbfbfb"}
  Plotly.react(lqsPlot, [{x: xs, type: "surface"}], {...base, xaxis: axis("x")})
}
```
"""


def lines_found(text):
    return [f.line for f in coj.scan_file(text.split("\n"))[0]]


def chunk(code):
    return "```{ojs}\n" + code + "\n```"


@pytest.mark.parametrize("text, line", [
    (LDS2467, 8),
    (chunk("{\n  const a = 1;\n}"), 2),
    (chunk("{ a: 1 }"), 2),
    # A return inside a function is that function's own.
    (chunk("{\n  const f = () => { return 3; };\n  f();\n}"), 2),
    (chunk("{\n  function f(x) { return x; }\n  f(1);\n}"), 2),
    (chunk("{\n  const o = {get(x) { return x; }};\n  o.get(1);\n}"), 2),
    (chunk("{\n  xs.forEach(function (x) { return x; });\n}"), 2),
    # A bare return, or the word somewhere else, returns nothing.
    (chunk("{\n  return;\n}"), 2),
    (chunk("{\n  return\n  5;\n}"), 2),
    (chunk("{\n  it.return(1);\n  f({return: 1});\n}"), 2),
    (chunk("{\n  // return 5\n  f('return 5', \"return 5\", `return 5`);\n  /* return 5 */\n}"), 2),
    (chunk("{\n  f(`${g({a: `}`})} return 5`);\n}"), 2),
    (chunk("{\n  s.replace(/[/{]return 5\\//g, '');\n}"), 2),
    # A block starts a cell after a line that ends one, or after ";".
    # A "/" at the start of a line after a closing brace opens a regex.
    (chunk("function f() { return 1; }\n/[/}]{2}/.test(s)\n{\n  a();\n}"), 4),
    (chunk("x = 4\n{\n  x;\n}"), 3),
    (chunk("x = 4; { x; }"), 2),
    (chunk("Math.max(1, 2)\n{\n  x;\n}"), 3),
    (chunk("xs = [1]\n{\n  xs;\n}"), 3),
    (chunk("s = `a`\n{\n  s;\n}"), 3),
    (chunk("function f() { return 1; }\n{\n  f();\n}"), 3),
    (chunk("import {a} from '@x/y'\n{\n  a();\n}"), 3),
    # A keyword after a dot is a property's name, and the line is complete.
    (chunk("y = a.return\n{\n  f();\n}"), 3),
    (chunk("y = d?.from\n{\n  f();\n}"), 3),
    # A keyword after a spread is still a keyword.
    (chunk("{\n  const a = [...new /[}]/.constructor('b')];\n}"), 2),
    ("```{ojs}\n//| echo: false\n{\n  f();\n}\n```", 3),
    ("```{ojs}\n//| label: output\n{\n  f();\n}\n//| output: false\n```", 3),
    ("```{ojs}\nmd`\n~~~\n`\n{\n  f();\n}\n```", 5),
    ("- item\n\n  ~~~{ojs}\n  { f(); }\n  ~~~", 4),
    ("<!-- closed --> text\n" + chunk("{ f(); }"), 3),
])
def test_silent_block_is_flagged(text, line):
    assert lines_found(text) == [line]


@pytest.mark.parametrize("text", [
    LDS2467.replace("\n{\n", "\nlqsRedraw = {\n"),
    chunk("{\n  return 5;\n}"),
    chunk("{\n  if (ready) { return 3; }\n}"),
    chunk("{\n  for (const x of xs) {\n    if (x) return x;\n  }\n}"),
    chunk("{\n  for await (const x of xs) { yield x; }\n}"),
    chunk("{\n  try { f(); } catch (e) { return e; }\n}"),
    chunk("{\n  const c = d3.create('svg');\n  while (true) { yield c.node(); }\n}"),
    chunk("{\n  const f = () => { return 3; };\n  return f();\n}"),
    chunk("{\n  const r = a / b;\n  return r / 2;\n}"),
    chunk("viewof x = {\n  f();\n}"),
    chunk("mutable x = {\n  f();\n}"),
    chunk("x =\n{\n  f();\n}"),
    chunk("function f()\n{\n  g();\n}"),
    chunk("async function f(a, b = g())\n{\n  g();\n}"),
    chunk("{\n  const r = (a) / b; return r / 2;\n}"),
    chunk("A = class\n{\n  f() { g(); }\n}"),
    chunk("class A extends mix(B, C) {\n  f() { g(); }\n}"),
    chunk("class A extends B\n{\n  f() { g(); }\n}"),
    chunk("f = (x) =>\n{\n  g(x);\n}"),
    chunk("{\n  const k = this.in / 2; return k / 2;\n}"),
    chunk("({a: 1})"),
    chunk("Plot.plot({\n  marks: []\n})"),
    chunk("import {a} from '@x/y'"),
    "```{ojs}\n//| output: false\n{\n  f();\n}\n```",
    "```{ojs}\n//| echo: false\n//| include: false\n{\n  f();\n}\n```",
    "```{ojs}\n//| eval: false\n{\n  f();\n}\n```",
    "````markdown\n```{ojs}\n{ f(); }\n```\n````",
    "```{{ojs}}\n{ f(); }\n```",
    "```js\n{ f(); }\n```",
    "```{r}\n{ f() }\n```",
    "<!--\n```{ojs}\n{ f(); }\n```\n-->",
    # Quarto refuses unbalanced code, so there is no page to print on.
    chunk("{\n  f(;\n}"),
    "```{ojs}\n{ f(); }",
])
def test_other_cells_pass(text):
    assert lines_found(text) == []


def test_two_blocks_are_two_findings():
    assert lines_found(chunk("{\n  f();\n}\n{\n  g();\n}")) == [2, 5]


def test_allow_comment_needs_a_reason():
    text = chunk("%s\n{\n  f();\n}")
    assert lines_found(text % "// check-ojs-blocks: allow: shows the slip") == []
    assert lines_found(text % "// check-ojs-blocks: allow:") == [3]
    assert lines_found(text % "/* check-ojs-blocks: allow: */") == [3]
    assert lines_found(chunk("{ // check-ojs-blocks: allow: a demo\n  f();\n}")) == []


def test_message_names_each_fix():
    message = coj.format_message(coj.scan_file(LDS2467.split("\n"))[0][0])
    assert "'redraw = { ... }'" in message
    assert "'//| output: false'" in message


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow
    git("config", "user.name", "t")
    (tmp_path / "page.qmd").write_text("# Page\n")
    (tmp_path / "old.qmd").write_text(LDS2467)
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    for key in ("GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE"):
        monkeypatch.delenv("COJ_" + key, raising=False)
    monkeypatch.setenv("COJ_BASE_REF", "HEAD")
    return tmp_path


def test_a_new_silent_block_fails(repo, monkeypatch, capsys):
    (repo / "page.qmd").write_text("# Page\n\n" + LDS2467)
    assert coj.main() == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=10::" in out
    assert "old.qmd" not in out
    monkeypatch.setenv("COJ_FAIL", "false")
    assert coj.main() == 0
    assert "::warning file=page.qmd,line=10::" in capsys.readouterr().out


def test_an_edit_inside_the_block_reports_it(repo, capsys):
    (repo / "old.qmd").write_text(LDS2467.replace('"keep"', '"stay"'))
    assert coj.main() == 1
    assert "file=old.qmd,line=8" in capsys.readouterr().out


def test_an_edit_outside_the_block_does_not_report_it(repo, capsys):
    (repo / "old.qmd").write_text(LDS2467.replace("0.1)", "0.2)") + "\nNew prose.\n")
    assert coj.main() == 0
    assert "No unnamed OJS block cell" in capsys.readouterr().out


def test_no_base_skips_under_its_own_name(repo, monkeypatch, capsys):
    monkeypatch.setenv("COJ_BASE_REF", "")
    assert coj.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the ojs-blocks check")


def test_whole_tree_reads_the_default_globs(repo, monkeypatch, capsys):
    monkeypatch.setenv("COJ_WHOLE_TREE", "true")
    assert coj.main() == 1
    assert "file=old.qmd,line=8" in capsys.readouterr().out


def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-ojs-blocks.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{coj.DEFAULT_GLOBS}'" in text
    assert coj._DEFAULT_FAIL is True
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: 'true'", action)
    assert re.search(r"fail:\n(?:.*\n)*?\s+default: true", workflow)
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"COJ_{var}:" in action
