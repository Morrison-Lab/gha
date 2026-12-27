"""Tests for check-crossref-targets. Run: python3 -m pytest check-crossref-targets/tests/ -q"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "check-crossref-targets.py"
spec = importlib.util.spec_from_file_location("check_crossref_targets", SCRIPT)
cxt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cxt)

READER = cxt.Reader(*cxt.patterns(cxt.DEFAULT_PREFIXES.split()))


def exr(ident, body="Show it."):
    return f"::: {{#{ident}}}\n## Title\n\n{body}\n:::\n"


def write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def ids(tmp_path, scope="document", docs=("hw.qmd",), **files):
    write(tmp_path, files)
    return sorted(f.id for f in cxt.tree_findings(tmp_path, list(docs), scope, READER))


def test_a_crossref_to_an_exercise_on_the_page_passes(tmp_path):
    assert ids(tmp_path, **{"hw.qmd": exr("exr-a") + "\nSee @exr-a.\n"}) == []


def test_a_crossref_to_an_exercise_the_document_lacks_is_flagged(tmp_path):
    assert ids(tmp_path, **{"hw.qmd": exr("exr-b", "Use @exr-a.")}) == ["exr-a"]


def test_an_included_definition_counts(tmp_path):
    assert ids(tmp_path, **{
        "hw.qmd": "{{< include exercises/_a.qmd >}}\n\n{{< include exercises/_b.qmd >}}\n",
        "exercises/_a.qmd": exr("exr-a"),
        "exercises/_b.qmd": exr("exr-b", "As in @exr-a, show it."),
    }) == []


def test_dropping_the_include_leaves_the_crossref_dangling(tmp_path):
    assert ids(tmp_path, **{
        "hw.qmd": "{{< include exercises/_b.qmd >}}\n",
        "exercises/_a.qmd": exr("exr-a"),
        "exercises/_b.qmd": exr("exr-b", "As in @exr-a, show it."),
    }) == ["exr-a"]


@pytest.mark.parametrize("definition", [
    "## Intro {#sec-a}\n",
    "$$\nx = 1\n$$ {#eq-a}\n",
    "![A plot.](a.png){#fig-a}\n",
    "```{r}\n#| label: fig-a\nplot(1)\n```\n",
    "```{r}\n#| lst-label: lst-a\nx <- 1\n```\n",
    "```{r}\n#| label: fig-a\n#| fig-subcap: [One, Two]\nplot(1); plot(2)\n```\n",
])
def test_each_way_of_defining_an_id(tmp_path, definition):
    ref = {"sec": "@sec-a", "eq": "@eq-a", "fig": "@fig-a and @fig-a-2", "lst": "@lst-a"}
    prefix = next(p for p in ref if f"{p}-a" in definition)
    assert ids(tmp_path, **{"hw.qmd": definition + f"\nSee {ref[prefix]}.\n"}) == []


@pytest.mark.parametrize("text", [
    "Write `@exr-a` to cite it.\n",
    "```markdown\nSee @exr-a.\n```\n",
    "<!-- See @exr-a. -->\n",
    "<!-- Over\n@exr-a\nlines. -->\n",
    "Mail me at someone@exr-a.example.\n",  # phi-allow: a made-up address
    "See @mcs:exr-a on the other site.\n",
    "See @fn-a, which is no crossref prefix.\n",
    "---\ntitle: \"@exr-a\"\n---\n\nText.\n",
    "<!-- check-crossref-targets: allow: rendered by the course site -->\nSee @exr-a.\n",
    "See @exr-a. <!-- check-crossref-targets: allow: rendered by the course site -->\n",
])
def test_what_is_not_a_crossref_or_is_exempt(tmp_path, text):
    assert ids(tmp_path, **{"hw.qmd": text}) == []


@pytest.mark.parametrize("text, expected", [
    ("The [squares](#exr-a) are even.\n", ["exr-a"]),
    ("The [squares](#exr-b) are even.\n", []),
    ("The [squares](#exr-b) follow @exr-a.\n", ["exr-a"]),
    ("The [old name](#exr-old) still works, and so does @exr-older.\n", []),
    ("A [heading](#an-automatic-id) has no crossref prefix.\n", []),
    ("On [another page](other.qmd#exr-a), as `check-quarto-links` reads.\n", []),
    ("On [another site](https://example.org/x.html#exr-a).\n", []),
    ("Write `[squares](#exr-a)` to link it.\n", []),
    ("See [squares](#exr-a). <!-- check-crossref-targets: allow: the lab site adds it -->\n", []),
])
def test_links_to_an_id(tmp_path, text, expected):
    renamed = exr("exr-b").replace("#exr-b", '#exr-b aliases="exr-old exr-older"')
    assert ids(tmp_path, **{"hw.qmd": renamed + "\n" + text}) == expected


def test_a_dead_link_says_that_it_goes_nowhere(tmp_path, capsys):
    write(tmp_path, {"p.qmd": "The [squares](#exr-a) and @exr-a.\n"})
    cxt.report(cxt.tree_findings(tmp_path, ["p.qmd"], "site", READER), "site", False)
    out = capsys.readouterr().out
    assert "::](#exr-a) names an id" in out and "so the link goes nowhere." in out
    assert "::@exr-a names an id" in out and "so Quarto prints ?@exr-a." in out


def test_a_pragma_needs_a_reason(tmp_path):
    assert ids(tmp_path, **{"hw.qmd": "<!-- check-crossref-targets: allow -->\nSee @exr-a.\n"}) == ["exr-a"]


def test_the_trailing_period_is_not_part_of_the_id(tmp_path):
    assert ids(tmp_path, **{"hw.qmd": exr("exr-a") + "\nSee @exr-a.\n\nSee [-@exr-a].\n"}) == []


def test_site_scope_accepts_an_id_on_another_page(tmp_path):
    files = {"a.qmd": exr("exr-a"), "b.qmd": "See @exr-a.\n"}
    assert ids(tmp_path, "site", ("a.qmd", "b.qmd"), **files) == []
    assert ids(tmp_path, "document", ("a.qmd", "b.qmd"), **files) == ["exr-a"]


def test_site_scope_reads_submodule_folders_but_not_build_output(tmp_path):
    write(tmp_path, {"mds/x.qmd": exr("def-a"), "_site/y.md": exr("def-b"),
                     "p.qmd": "See @def-a and @def-b.\n"})
    assert sorted(f.id for f in cxt.tree_findings(tmp_path, ["p.qmd"], "site", READER)) == ["def-b"]


def test_one_annotation_names_every_document_it_dangles_in(tmp_path, capsys):
    write(tmp_path, {"_b.qmd": "Use @exr-a.\n", "one.qmd": "{{< include _b.qmd >}}\n",
                     "two.qmd": "{{< include _b.qmd >}}\n"})
    cxt.report(cxt.tree_findings(tmp_path, ["one.qmd", "two.qmd"], "document", READER),
               "document", True)
    out = capsys.readouterr().out
    assert out.count("::error file=_b.qmd,line=1::@exr-a") == 1 and "(in one.qmd, two.qmd)" in out


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],  # phi-allow
                   cwd=repo, check=True, capture_output=True)


def run(repo, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("CXT_")}
    proc = subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, env={**clean, **env},
                          capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    write(tmp_path, {
        "exercises/_a.qmd": exr("exr-a"),
        "exercises/_b.qmd": exr("exr-b", "As in @exr-a, show it."),
        "Homework/hw.qmd": "{{< include ../exercises/_a.qmd >}}\n\n{{< include ../exercises/_b.qmd >}}\n",
        "Homework/old.qmd": "See @exr-gone.\n",
    })
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


DOCUMENT = {"CXT_SCOPE": "document", "CXT_BASE_REF": "HEAD~1"}


def commit(repo, name, text):
    (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")


def test_a_dropped_include_is_reported_on_the_untouched_line(repo):
    commit(repo, "Homework/hw.qmd", "{{< include ../exercises/_b.qmd >}}\n")
    code, out = run(repo, **DOCUMENT)
    assert code == 0
    assert "::warning file=exercises/_b.qmd,line=4::@exr-a" in out and "exr-gone" not in out
    assert run(repo, **DOCUMENT, CXT_FAIL="true")[0] == 1


def test_an_older_finding_is_not_reported(repo):
    commit(repo, "Homework/hw.qmd", "Intro.\n\n{{< include ../exercises/_a.qmd >}}\n\n"
           "{{< include ../exercises/_b.qmd >}}\n")
    code, out = run(repo, **DOCUMENT, CXT_FAIL="true")
    assert code == 0 and "::" not in out


def test_a_renamed_id_is_reported(repo):
    commit(repo, "exercises/_a.qmd", exr("exr-a-new"))
    assert "@exr-a names an id" in run(repo, **DOCUMENT)[1]


def test_it_skips_without_a_base(repo):
    code, out = run(repo, CXT_FAIL="true")
    assert code == 0 and "Skipping" in out and "::warning" not in out
    code, out = run(repo, CXT_FAIL="true", CXT_BASE_REF="nope")
    assert code == 0 and "::warning::Skipping" in out


def test_whole_tree_and_the_inputs_that_narrow_it(repo):
    whole = {"CXT_WHOLE_TREE": "true", "CXT_FAIL": "true"}
    code, out = run(repo, **whole)
    assert code == 1 and "@exr-gone" in out
    assert run(repo, **whole, CXT_PATHS_IGNORE="Homework/old.qmd")[0] == 0
    assert run(repo, **whole, CXT_GLOBS="Homework/hw.qmd")[0] == 0
    assert run(repo, **whole, CXT_PREFIXES="sec fig")[0] == 0
    code, out = run(repo, **whole, CXT_SCOPE="typo")
    assert code == 2 and "unknown scope" in out


def test_declared_defaults_agree():
    root = HERE.parent.parent
    for path in ("check-crossref-targets/action.yml",
                 ".github/workflows/check-crossref-targets.yml"):
        text = (root / path).read_text()
        assert f"default: '{cxt.DEFAULT_GLOBS}'" in text, path
        assert f"default: '{cxt.DEFAULT_SCOPE}'" in text, path
        assert f"default: '{cxt.DEFAULT_PREFIXES}'" in text, path
        fail = text.split("\n      fail:\n" if "workflows" in path else "\n  fail:\n")[1]
        default = next(x for x in fail.splitlines() if x.strip().startswith("default:"))
        assert default.split(":")[1].strip().strip("'") == str(cxt._DEFAULT_FAIL).lower(), path
