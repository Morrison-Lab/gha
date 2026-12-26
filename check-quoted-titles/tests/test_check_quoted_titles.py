"""Tests for check-quoted-titles. Run: python3 -m pytest check-quoted-titles/tests/ -q"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-quoted-titles.py"
spec = importlib.util.spec_from_file_location("check_quoted_titles", SCRIPT)
cqt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cqt)

DEFAULTS = cqt.Rules(tuple(cqt.DEFAULT_PREFIXES.split()), cqt.DEFAULT_MIN_WORDS, "",
                     tuple(cqt.DEFAULT_CUE_WORDS.split()))
BANK = DEFAULTS._replace(min_words=1, separator=": ")
TITLE = "Squares: the sum of two odd squares"


def exr(ident, title=TITLE, body="Show it."):
    return f"::: {{#{ident}}}\n## {title}\n\n{body}\n:::\n"


def write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def quotes(tmp_path, page, rules=DEFAULTS, **files):
    write(tmp_path, {"exercises/_a.qmd": exr("exr-a"), "hw.qmd": page, **files})
    return [(f.quote, f.ids) for f in cqt.tree_findings(tmp_path, ["hw.qmd"], rules)]


def test_a_quoted_exercise_title_is_flagged_with_its_crossref(tmp_path):
    assert quotes(tmp_path, f'As in "{TITLE}", show it.\n') == \
        [(TITLE.casefold(), ("exr-a",))]


@pytest.mark.parametrize("quote", [
    f"\u201c{TITLE}\u201d", f"\u2018{TITLE}\u2019",
    '"Squares: the sum of\ntwo odd squares"', '"Squares: the sum of two [odd](#def-odd) squares"',
    '"squares: THE sum of two odd squares"',
])
def test_quote_styles_line_breaks_links_and_case_all_match(tmp_path, quote):
    assert len(quotes(tmp_path, f"As in {quote}, show it.\n")) == 1


def test_a_title_attribute_and_a_section_heading_are_titles(tmp_path):
    files = {
        "notes/_b.qmd": '::: {#thm-b title="The sum of two odd numbers is even"}\nProof.\n:::\n',
        "notes/c.qmd": "## Proof by contradiction, step by step {#sec-c}\n\nText.\n",
    }
    page = ('See "The sum of two odd numbers is even" and\n'
            '"Proof by contradiction, step by step".\n')
    assert sorted(ids for _, ids in quotes(tmp_path, page, **files)) == [("sec-c",), ("thm-b",)]


def test_only_the_first_heading_of_a_div_is_its_title(tmp_path):
    files = {"exercises/_h.qmd": exr("exr-h", body="#### A hint that is long enough\n\nUse it.")}
    assert quotes(tmp_path, 'Read "A hint that is long enough".\n', **files) == []


def test_a_nested_bare_class_div_keeps_the_outer_title(tmp_path):
    files = {"exercises/_n.qmd": "::: {#exr-n}\n::: hint\nA hint.\n:::\n\n"
                                 "## Squares: a title after a nested div\n\nShow it.\n:::\n"}
    assert quotes(tmp_path, 'As in "Squares: a title after a nested div".\n', **files) == \
        [("squares: a title after a nested div", ("exr-n",))]


def test_a_definition_title_is_not_a_default_prefix(tmp_path):
    files = {"notes/_d.qmd": exr("def-d", "Square of an odd integer here")}
    page = 'The phrase "square of an odd integer here" is used.\n'
    assert quotes(tmp_path, page, **files) == []
    rules = DEFAULTS._replace(prefixes=DEFAULTS.prefixes + ("def",))
    assert len(quotes(tmp_path, page, rules, **files)) == 1


def test_a_title_shorter_than_min_words_is_not_matched(tmp_path):
    files = {"exercises/_s.qmd": exr("exr-s", "Odd squares")}
    assert quotes(tmp_path, 'We call these "odd squares".\n', **files) == []
    assert len(quotes(tmp_path, 'We call these "odd squares".\n', BANK, **files)) == 1


@pytest.mark.parametrize("page", [
    f"```\n\"{TITLE}\"\n```\n",
    f"Use `\"{TITLE}\"` here.\n",
    f"<!-- Split from \"{TITLE}\". -->\n",
    f"---\ntitle: \"{TITLE}\"\n---\n\nText.\n",
    f"It's the case of {TITLE}'s sum.\n",
    f"<!-- check-quoted-titles: allow: quoting the old title -->\nAs in \"{TITLE}\".\n",
    f"As in \"{TITLE}\". <!-- check-quoted-titles: allow: quoting the old title -->\n",
])
def test_what_is_not_read(tmp_path, page):
    assert quotes(tmp_path, page) == []


def test_an_allow_comment_with_no_reason_exempts_nothing(tmp_path):
    page = f"<!-- check-quoted-titles: allow -->\nAs in \"{TITLE}\".\n"
    assert len(quotes(tmp_path, page)) == 1


def test_the_group_rules(tmp_path):
    assert quotes(tmp_path, 'As in "Squares: a part since renamed".\n') == []
    assert quotes(tmp_path, 'As in "Squares: a part since renamed".\n', BANK) == \
        [("squares: a part since renamed", ())]
    assert quotes(tmp_path, 'As in "Cubes: a group since renamed".\n', BANK) == []
    assert len(quotes(tmp_path, 'As in "Cubes: a group since renamed" above.\n', BANK)) == 1
    assert len(quotes(tmp_path, 'As in "Cubes: a group since renamed"), earlier.\n', BANK)) == 1
    assert quotes(tmp_path, 'As in "Cubes: a group since renamed" above.\n',
                  BANK._replace(cues=())) == []


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],  # phi-allow
                   cwd=repo, check=True, capture_output=True)


def run(repo, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("CQT_")}
    proc = subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env={**clean, **env},
                          capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    write(tmp_path, {
        "exercises/_a.qmd": exr("exr-a"),
        "exercises/_b.qmd": exr("exr-b", "Cubes: the sum of two odd cubes"),
        "Homework/hw.qmd": "{{< include ../exercises/_a.qmd >}}\n",
        "Homework/old.qmd": 'As in "Cubes: the sum of two odd cubes", show it.\n',
    })
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def commit(repo, name, text):
    (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")


def test_a_new_quote_is_reported_and_an_older_one_is_not(repo):
    commit(repo, "Homework/hw.qmd", f'As in "{TITLE}", show it.\n')
    code, out = run(repo, CQT_BASE_REF="HEAD~1")
    assert code == 1
    assert "::error file=Homework/hw.qmd,line=1::" in out and "write @exr-a" in out
    assert "old.qmd" not in out
    assert run(repo, CQT_BASE_REF="HEAD~1", CQT_FAIL="false")[0] == 0


def test_renaming_a_title_to_one_a_quote_names_is_reported(repo):
    write(repo, {"Homework/hw.qmd": 'As in "Squares: the sum of two even squares".\n'})
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "quote")
    commit(repo, "exercises/_a.qmd", exr("exr-a", "Squares: the sum of two even squares"))
    assert "write @exr-a" in run(repo, CQT_BASE_REF="HEAD~1")[1]


def test_it_skips_without_a_base(repo):
    code, out = run(repo)
    assert code == 0 and "Skipping" in out and "::warning" not in out
    code, out = run(repo, CQT_BASE_REF="nope")
    assert code == 0 and "::warning::Skipping" in out


def test_whole_tree_and_the_inputs_that_narrow_it(repo):
    code, out = run(repo, CQT_WHOLE_TREE="true")
    assert code == 1 and "old.qmd" in out
    assert run(repo, CQT_WHOLE_TREE="true", CQT_PATHS_IGNORE="Homework/old.qmd")[0] == 0
    assert run(repo, CQT_WHOLE_TREE="true", CQT_GLOBS="Homework/hw.qmd")[0] == 0
    assert run(repo, CQT_WHOLE_TREE="true", CQT_PREFIXES="sec thm")[0] == 0
    assert run(repo, CQT_WHOLE_TREE="true", CQT_MIN_WORDS="9")[0] == 0


def test_the_group_inputs_reach_the_script(repo):
    commit(repo, "Homework/hw.qmd", 'As in "Cubes: a renamed part" above.\n')
    assert run(repo, CQT_BASE_REF="HEAD~1")[0] == 0
    assert run(repo, CQT_BASE_REF="HEAD~1", CQT_GROUP_SEPARATOR=": ")[0] == 1
    assert run(repo, CQT_BASE_REF="HEAD~1", CQT_GROUP_SEPARATOR=": ",
               CQT_CUE_WORDS="below")[0] == 1  # "Cubes" is still a known group
    commit(repo, "Homework/hw.qmd", 'As in "Rings: a renamed group" above.\n')
    assert run(repo, CQT_BASE_REF="HEAD~2", CQT_GROUP_SEPARATOR=": ")[0] == 1
    assert run(repo, CQT_BASE_REF="HEAD~2", CQT_GROUP_SEPARATOR=": ",
               CQT_CUE_WORDS="below")[0] == 0


def test_declared_defaults_agree():
    root = HERE.parent.parent
    for path in ("check-quoted-titles/action.yml",
                 ".github/workflows/check-quoted-titles.yml"):
        text = (root / path).read_text()
        assert f"default: '{cqt.DEFAULT_GLOBS}'" in text, path
        assert f"default: '{cqt.DEFAULT_PREFIXES}'" in text, path
        assert f"default: '{cqt.DEFAULT_MIN_WORDS}'" in text, path
        assert f"default: '{cqt.DEFAULT_CUE_WORDS}'" in text, path
        fail = text.split("\n      fail:\n" if "workflows" in path else "\n  fail:\n")[1]
        default = next(x for x in fail.splitlines() if x.strip().startswith("default:"))
        assert default.split(":")[1].strip().strip("'") == str(cqt._DEFAULT_FAIL).lower(), path
