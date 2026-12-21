"""Unit tests for check-figure-keys.

Covers each encoding (dashed, thick, color, bold) in one table, beside the
one-style-throughout case of each, where a key may sit (fig-cap, an enclosing #fig- div, the 3
lines of text before the fence), the allow pragma and its required reason,
link-label parsing, diagram types other than flowcharts, `file:` diagrams,
diff scoping with moved lines, the skip-not-fallback guard, and the defaults
the action, the reusable workflow and the script must agree on.

The script's name has hyphens, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_figure_keys", _DIR / "check-figure-keys.py"
)
assert _spec is not None and _spec.loader is not None
cfk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cfk)

FENCE = "`" * 3


def chunk(body: str, cap: str = "", before: str = "Text.\n\n") -> str:
    opts = "%%| label: fig-x\n" + (f'%%| fig-cap: "{cap}"\n' if cap else "")
    return f"{before}{FENCE}{{mermaid}}\n{opts}{body}{FENCE}\n"


def kinds(text: str, path: str = ""):
    return [f.kind for f in cfk.scan_file(text.split("\n"), path)]


# The motivating case, shaped like csci201's week diagrams on main before
# csci201 PR 253: dashed arrows and a caption that names only bold.
WEEK = (
    "flowchart TB\n"
    '  t_logic["propositional logic"]\n'
    '  t_sets["sets"]\n'
    "  t_logic --> t_predicates\n"
    "  t_logic -.-> t_sets\n"
    "  style t_logic fill:#DCEAF9,stroke:#1565C0,stroke-width:2px\n"
    "  style t_predicates fill:#DCEAF9,stroke:#1565C0,stroke-width:4px,font-weight:bold\n"
    "  style t_sets fill:#DCEAF9,stroke:#1565C0,stroke-width:4px,font-weight:bold\n"
)
WEEK_CAP = "The topics of week 2, in bold, and the topics they build on."


def test_motivating_week_diagram_is_flagged_for_dashed_only():
    assert kinds(chunk(WEEK, WEEK_CAP)) == ["dashed"]


def test_message_names_the_arrow_and_the_pragma():
    f = cfk.scan_file(chunk(WEEK, WEEK_CAP).split("\n"))[0]
    msg = cfk.format_message(f)
    assert "draws dashed arrows (-.->)" in msg
    assert "never say what a dashed arrow means" in msg
    assert "<!-- check-figure-keys: allow: <reason> -->" in msg
    assert f.start == 3


def test_caption_naming_dashed_passes():
    cap = WEEK_CAP + " A dashed arrow is an inferred link."
    assert kinds(chunk(WEEK, cap)) == []


def test_key_in_three_lines_before_passes():
    before = "A dashed arrow is an inferred link.\n\n"
    assert kinds(chunk(WEEK, WEEK_CAP, before=before)) == []


def test_key_four_lines_before_does_not_count():
    before = "Dashed arrows are inferred.\none\ntwo\nthree\n"
    assert kinds(chunk(WEEK, WEEK_CAP, before=before)) == ["dashed"]


def test_key_before_an_earlier_fence_does_not_count():
    before = f"Dashed arrows are inferred.\n{FENCE}\ncode\n{FENCE}\n"
    assert kinds(chunk(WEEK, WEEK_CAP, before=before)) == ["dashed"]


def test_key_in_a_comment_does_not_count():
    before = "<!-- dashed arrows are inferred -->\n"
    assert kinds(chunk(WEEK, WEEK_CAP, before=before)) == ["dashed"]


def test_key_in_fig_div_caption_passes():
    body = chunk(WEEK, before="")
    text = f"::: {{#fig-week}}\n\n{body}\nA dashed arrow is inferred; bold topics are new.\n:::\n"
    assert kinds(text) == []


def test_fig_alt_is_not_a_key():
    text = chunk(WEEK, WEEK_CAP).replace(
        "%%| label", '%%| fig-alt: "dashed arrows are inferred"\n%%| label')
    assert kinds(text) == ["dashed"]


FL = "flowchart LR\n  a --> b\n"
RED_GREEN = FL + "  style a fill:#f00\n  style b fill:#0f0\n"


@pytest.mark.parametrize("body, cap, expected", [
    # One style throughout needs no key.
    ("flowchart LR\n  a --> b\n  b --> c\n", "", []),
    ("flowchart LR\n  a -.-> b\n  b -.- c\n", "", []),
    # Links: invisible and text links, and arrows inside labels.
    ("flowchart LR\n  a -.-> b\n  b ~~~ c\n", "", []),
    ("flowchart LR\n  a -. maybe .-> b\n  b --> c\n", "", ["dashed"]),
    ("flowchart LR\n  a -- yes --> b\n  a --- c --- d\n", "", []),
    ('flowchart LR\n  a["x -.-> y"] --> b\n', "", []),
    # Thick links, keyed by "bold".
    ("flowchart LR\n  a ==> b\n  b --> c\n", "", ["thick"]),
    ("flowchart LR\n  a ==> b\n  b --> c\n", "The main path is in bold.", []),
    # linkStyle.
    (FL + "  b --> c\n  linkStyle 1 stroke-dasharray:4\n", "", ["dashed"]),
    (FL + "  linkStyle default stroke:#f00,stroke-width:3px\n", "", []),
    # Node colors, from style, classDef, class, ::: and classDef default.
    (RED_GREEN, "", ["color"]),
    (FL + "  style a fill:#f00\n  style b fill:#f00\n", "", []),
    (FL + "  style a fill:#f00\n", "", ["color"]),
    (RED_GREEN, "Red boxes are required; green ones are optional.", []),
    ("flowchart LR\n  a:::hot --> b\n  classDef hot fill:#f00\n", "", ["color"]),
    (FL + "  classDef c fill:#f00\n  class a,b c\n", "", []),
    (FL + "  classDef default fill:#f00\n  style a fill:#f00\n", "", []),
    # Bold nodes.
    (FL + "  style a font-weight:bold\n", "", ["bold"]),
    (FL + "  style a font-weight:bold\n  style b font-weight:bold\n", "", []),
    # Diagram types other than flowcharts are not read.
    ("sequenceDiagram\n  A->>B: hi\n  B-->>A: ok\n", "", []),
])
def test_encodings(body, cap, expected):
    assert kinds(chunk(body, cap)) == expected


def test_plain_mermaid_fence_is_read():
    text = f"Text.\n\n{FENCE}mermaid\nflowchart LR\n  a -.-> b\n  b --> c\n{FENCE}\n"
    assert kinds(text) == ["dashed"]


def test_other_fence_is_not_read():
    text = f"{FENCE}text\nflowchart LR\n  a -.-> b\n  b --> c\n{FENCE}\n"
    assert kinds(text) == []


def test_file_diagram_is_read(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "g.mmd").write_text("flowchart LR\n  a -.-> b\n  b --> c\n")
    text = chunk("%%| file: g.mmd\n")
    assert kinds(text, "d/page.qmd") == ["dashed"]


# -- allow pragma ---------------------------------------------------------------

def test_allow_pragma_with_reason_exempts():
    before = "Text.\n\n<!-- check-figure-keys: allow: key drawn as a legend node -->\n"
    assert kinds(chunk(WEEK, WEEK_CAP, before=before)) == []


def test_allow_pragma_without_reason_exempts_nothing():
    before = "Text.\n\n<!-- check-figure-keys: allow: -->\n"
    assert kinds(chunk(WEEK, WEEK_CAP, before=before)) == ["dashed"]


def test_allow_pragma_before_fig_div_exempts():
    body = chunk(WEEK, before="")
    text = ("<!-- check-figure-keys: allow: legend inside -->\n"
            f"::: {{#fig-week}}\n\n{body}\nWeek two.\n:::\n")
    assert kinds(text) == []


# -- diff scoping ----------------------------------------------------------------

def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    _git(tmp_path, "config", "user.name", "t")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _write(repo, name, text):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", name)


def _commit(repo, name, text):
    _write(repo, name, text)
    _git(repo, "commit", "-q", "-m", "c")


def _run(base):
    return cfk.run_check(base, cfk.DEFAULT_GLOBS.split(), [], False)


DOC = chunk(WEEK, WEEK_CAP)


def test_untouched_diagram_is_grandfathered(repo):
    _commit(repo, "old.qmd", DOC)
    _write(repo, "old.qmd", DOC + "\nA new paragraph.\n")
    report = _run("HEAD")
    assert not report.skipped and report.findings == []


def test_editing_a_diagram_line_flags_it(repo):
    _commit(repo, "old.qmd", DOC)
    _write(repo, "old.qmd", DOC.replace("flowchart TB", "flowchart LR"))
    assert [(p, f.start, f.kind) for p, f in _run("HEAD").findings] == [
        ("old.qmd", 3, "dashed")]


def test_adding_the_key_clears_the_diagram(repo):
    _commit(repo, "old.qmd", DOC)
    _write(repo, "old.qmd", DOC.replace(WEEK_CAP, WEEK_CAP + " Dashed arrows are inferred."))
    assert _run("HEAD").findings == []


def test_moving_a_diagram_does_not_flag_it(repo):
    _commit(repo, "a.qmd", DOC)
    _write(repo, "a.qmd", "Intro.\n")
    _write(repo, "b.qmd", DOC)
    assert _run("HEAD").findings == []


def test_no_base_ref_skips_instead_of_scanning_the_tree(repo):
    _commit(repo, "old.qmd", DOC)
    assert _run("").skipped


def test_unresolvable_base_ref_skips(repo):
    _commit(repo, "old.qmd", DOC)
    assert _run("no-such-ref").skipped


def test_whole_tree_flags_every_diagram(repo):
    _commit(repo, "old.qmd", DOC)
    _commit(repo, "notes.txt", DOC)
    report = cfk.run_check("", cfk.DEFAULT_GLOBS.split(), [], True)
    assert [(p, f.start) for p, f in report.findings] == [("old.qmd", 3)]


def test_paths_ignore_is_honoured(repo):
    _commit(repo, "old.qmd", DOC)
    ignores = cfk.diffscope.compile_ignores(["old.qmd"])
    assert cfk.run_check("", cfk.DEFAULT_GLOBS.split(), ignores, True).findings == []


# -- defaults agree across script, action and workflow ----------------------

def test_defaults_agree_across_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-figure-keys.yml").read_text(encoding="utf-8")
    assert cfk._DEFAULT_FAIL is False
    assert "default: 'false'" in action.split("  fail:")[1].split("runs:")[0]
    assert "default: false" in workflow.split("      fail:")[1].split("jobs:")[0]
    assert f"default: '{cfk.DEFAULT_GLOBS}'" in action
    assert f"default: '{cfk.DEFAULT_GLOBS}'" in workflow
    for name in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CFK_{name}" in action


def test_main_exit_codes(repo, monkeypatch):
    _commit(repo, "old.qmd", DOC)
    monkeypatch.setenv("CFK_WHOLE_TREE", "true")
    assert cfk.main() == 0
    monkeypatch.setenv("CFK_FAIL", "true")
    assert cfk.main() == 1
