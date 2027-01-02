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
    "![A plot.](a.png){.wide #fig-a}\n",
    "![A plot.](a.png){.wide#fig-a}\n",
    "```{r}\n#| label: fig-a\nplot(1)\n```\n",
    "```{r}\n#| lst-label: lst-a\nx <- 1\n```\n",
    "```{r}\n#| label: fig-a\n#| fig-subcap: [One, Two]\nplot(1); plot(2)\n```\n",
])
def test_each_way_of_defining_an_id(tmp_path, definition):
    ref = {"sec": "@sec-a", "eq": "@eq-a", "fig": "@fig-a and @fig-a-2", "lst": "@lst-a"}
    prefix = next(p for p in ref if f"{p}-a" in definition)
    assert ids(tmp_path, **{"hw.qmd": definition + f"\nSee {ref[prefix]}.\n"}) == []


@pytest.mark.parametrize("target", ["#exr-a", "https://example.org/x.html#exr-a"])
def test_a_link_target_in_a_formula_defines_no_id(tmp_path, target):
    formula = "$$\nx = 1 \\quad \\text{(\\href{%s}{squares})}\n$$ {#eq-x}\n" % target
    assert ids(tmp_path, **{"hw.qmd": formula + "\nSee @exr-a.\n"}) == ["exr-a"]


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


def formulas(tmp_path, page="p.qmd"):
    """The ids of the findings that are inside a formula."""
    return [f.id for f in cxt.tree_findings(tmp_path, [page], "site", READER)
            if f.kind == cxt.FORMULA]


STEP = exr("exr-a") + "\n$$\n\\ba\ny &= x\n&& \\text{(@exr-a)}\n\\ea\n$$\n"


@pytest.mark.parametrize("text, expected", [
    ("$$\ny = x && \\text{(@exr-a)}\n$$ {#eq-b}\n", ["exr-a"]),
    ("$$y = x \\text{ by @exr-a}$$\n", ["exr-a"]),
    ("So $y = x \\text{ by @exr-a}$.\n", ["exr-a"]),
    # An id nothing defines is one finding, about the formula.
    ("So $y = x \\text{ by @exr-gone}$.\n", ["exr-gone"]),
    ("$$\ny = x\n$$\n\nAs in @exr-a, $x = 1$, and @exr-a again.\n", []),
    # Dollar signs that Pandoc reads as prices.
    ("It costs $5, as @exr-a shows.\n", []),
    ("It costs $5, as @exr-a shows, not $6.\n", []),
    ("It costs $5 (@exr-a)$6.\n", []),
    ("It costs $5 (@exr-a) or $x$.\n", []),
    ("It costs US$ 5 (@exr-a)$.\n", []),
    ("It costs \\$5 (@exr-a)\\$.\n", []),
    ("It costs \\$5 (@exr-a)$.\n", []),
    # A price before formulas does not shift the pairs.
    ("It costs $5, so let $x$/(@exr-a)/$y$.\n", []),
    ("It costs $5 and $\\text{(@exr-a)}$.\n", ["exr-a"]),
    ("$x\n\\text{(@exr-a)}$ runs over a line.\n", ["exr-a"]),
    ("$\\text{if $x$, by @exr-a}$\n", ["exr-a"]),
    ("$x\\$ \\text{(@exr-a)}$\n", ["exr-a"]),
    ("$ x \\text{(@exr-a)}$\n", []),
    ("So \\( x \\text{ by @exr-a} \\) is text.\n", []),
    # A ``$$`` that nothing closes is text.
    ("Bash writes its PID as $$, as @exr-a shows.\n", []),
    ("- Bash writes $$.\n- As in @exr-a.\n- Or $$.\n", []),
    ("## Bash writes $$\nSee @exr-a, or $$.\n", []),
    ("| $$ | a |\n| @exr-a | $$ |\n", []),
    ("::: note\nIt is $$\n:::\nSee @exr-a, or $$.\n", []),
    ("- $$\n  - x \\text{(@exr-a)}\n  $$\n", []),
    ("$$\n- x \\text{(@exr-a)}\n$$\n", ["exr-a"]),
    ("> $$\n> x \\text{(@exr-a)}\n> $$\n", ["exr-a"]),
    # A code span over a line break, and a TeX comment.
    ("`$$\n\\text{(@exr-a)} $$`\n", []),
    ("$$\nx % was @exr-a\n$$\n", []),
    ("$$\nx % so\ny \\text{(@exr-a)}\n$$\n", ["exr-a"]),
    ("$$\n5\\% \\text{(@exr-a)}\n$$\n", ["exr-a"]),
    ("With 5% off, $x \\text{(@exr-a)}$.\n", ["exr-a"]),
    # Inline R in a formula, at its end or its start.
    ("The slope is $`r b`$, as in @exr-a ($n = 10$).\n", []),
    ("The slope is $`r round(b,\n2)`$, as in @exr-a ($n = 10$).\n", []),
    ("- $\\mu = `r a`$: see @exr-a for ($\\omega$).\n", []),
    ("So $`r b` \\text{ by @exr-a}$.\n", ["exr-a"]),
    ("$$\n`r b\n` % @exr-a\n$$\n", []),
    ("$$\n% `r b\n` \\text{(@exr-a)}\n$$\n", ["exr-a"]),
    # Pandoc's Markdown starts no heading or list in the middle of a paragraph.
    ("It costs $5\n## See @exr-a costs$\n", ["exr-a"]),
    # A link in a formula is not a crossref.
    ("$x \\text{[s](#exr-a)}$\n", []),
    # A blank line ends a display that was never closed.
    ("$$\ny = x\n\nAs in @exr-a.\n", []),
    ("$$\ny = x <!-- @exr-a -->\n$$\n", []),
    ("```markdown\n$$\n\\text{(@exr-a)}\n$$\n```\n", []),
])
def test_a_crossref_inside_a_formula(tmp_path, text, expected):
    write(tmp_path, {"p.qmd": exr("exr-a") + "\n" + text})
    assert formulas(tmp_path) == expected
    assert len(cxt.tree_findings(tmp_path, ["p.qmd"], "site", READER)) == len(expected)


@pytest.mark.parametrize("pragma, text, expected", [
    ("<!-- check-crossref-targets: allow: shows the raw id -->\n",
     "$$\nx\n&& \\text{(@exr-a)}\n$$\n", []),
    ("<!-- check-crossref-targets: allow -->\n",
     "$$\nx\n&& \\text{(@exr-a)}\n$$\n", ["exr-a"]),
    # It covers that display, not the next one.
    ("<!-- check-crossref-targets: allow: shows the raw id -->\n",
     "$$\nx\n$$\n\n$$\nx\n&& \\text{(@exr-a)}\n$$\n", ["exr-a"]),
])
def test_a_pragma_above_a_display_covers_it(tmp_path, pragma, text, expected):
    write(tmp_path, {"p.qmd": exr("exr-a") + "\n" + pragma + text})
    assert formulas(tmp_path) == expected


def test_a_pragma_above_a_display_does_not_cover_the_text_after_it(tmp_path):
    write(tmp_path, {"p.qmd": "<!-- check-crossref-targets: allow: shows the raw id -->\n"
                              "$$\nx \\text{(@exr-a)}\n$$ and @exr-gone.\n"})
    found = cxt.tree_findings(tmp_path, ["p.qmd"], "site", READER)
    assert [(f.id, f.kind) for f in found] == [("exr-gone", cxt.CROSSREF)]


QWX = {"_extensions/Morrison-Lab/qwx/_extension.yml":
       "contributes:\n  filters:\n    - cross-page-refs.lua\n    - math-xrefs.lua\n"}
LAB = {"_extensions/lab/_extension.yml":
       "contributes:\n  formats:\n    html:\n      filters: [math-xrefs.lua]\n"}
OTHER = {"_extensions/me/other/_extension.yml":
         "contributes:\n  filters:\n    # - math-xrefs.lua\n    - other.lua\n"}


@pytest.mark.parametrize("files", [
    {"_quarto.yml": "filters:\n  - math-xrefs.lua\n"},
    {"_quarto.yml": "filters:\n  - 'filters/math-xrefs.lua'  # link ids in math\n"},
    {"_quarto.yml": "filters:\n  - path: filters/math-xrefs.lua\n    at: pre-quarto\n"},
    {"_quarto.yml": "filters:\n  - at: pre-quarto\n    path: math-xrefs.lua\n"},
    {"_quarto.yml": "filters: [other.lua, \"math-xrefs.lua\"]\n"},
    {"_quarto-website.yml": "format:\n  html:\n    filters:\n      - math-xrefs.lua\n"},
    {"_quarto.yml": "filters:\n  - Morrison-Lab/qwx\n", **QWX},
    {"_quarto.yml": "filters:\n  - qwx\n", **QWX},
    {"_quarto.yml": "filters: [other.lua,\n  math-xrefs.lua]\n"},
    {"_quarto.yml": "filters:\n  - {path: math-xrefs.lua, at: pre-quarto}\n"},
    {"_quarto.yml": "filters: math-xrefs.lua\n"},
    {"_quarto.yml": "x: !expr f()\nfilters: [math-xrefs.lua]\n"},
    {"_quarto.yml": "metadata-files: [conf/_a.yml]\n",
     "conf/_a.yml": "metadata-files: [/_b.yml]\n",
     "_b.yml": "metadata-files: [conf/_a.yml]\nformat:\n  html:\n    filters: [math-xrefs.lua]\n"},
    {"chapters/p.qmd": "---\nmetadata-files:\n  - _f.yml\n---\n\n" + STEP,
     "chapters/_f.yml": "filters: [math-xrefs.lua]\n"},
    {"_quarto.yml": "format: lab-html\n", **LAB},
    {"_quarto.yml": "format:\n  html: default\n  lab-html+x:\n    toc: true\n", **LAB},
    {"_quarto.yml": "project:\n  type: lab\n", **LAB},
    # What cannot be read is not reported.
    {"_quarto.yml": "filters: [\n"},
    {"chapters/_metadata.yml": "filters:\n  - ../math-xrefs.lua\n"},
    {"chapters/p.qmd": "---\nfilters:\n  - math-xrefs.lua\n---\n\n" + STEP},
])
def test_a_document_that_loads_the_filter_passes(tmp_path, files):
    write(tmp_path, {"chapters/p.qmd": STEP, **files})
    assert formulas(tmp_path, "chapters/p.qmd") == []


@pytest.mark.parametrize("files", [
    {},
    {"_quarto.yml": "filters:\n  # - math-xrefs.lua\n  - other.lua\n"},
    {"_quarto.yml": "# Morrison-Lab/qwx has math-xrefs.lua\nproject:\n  type: website\n", **QWX},
    # rme loads two of the extension's filters by path, and not this one.
    {"_quarto.yml": "filters:\n  - _extensions/Morrison-Lab/qwx/cross-page-refs.lua\n", **QWX},
    {"_quarto.yml": "filters:\n  - me/other\n", **OTHER},
    {"_quarto.yml": "filters:\n  - not-math-xrefs.lua\n"},
    {"slides/_metadata.yml": "filters:\n  - math-xrefs.lua\n"},
    # An entry too long to be a file name.
    {"_quarto.yml": "filters:\n  - " + "y" * 300 + "\n", **QWX},
    # The name under another key.
    {"_quarto.yml": "project:\n  resources: [math-xrefs.lua]\ncategories: [qwx]\n", **QWX},
    {"_quarto.yml": "title: !expr f()\nfilters: [other.lua]\n"},
    {"_quarto.yml": "description: |\n  - math-xrefs.lua\n"},
    {"_quarto.yml": "metadata-files: [gone.yml]\nformat: lab-html\n"},
    {"_quarto-x.yml/a.txt": "A folder.\n"},
])
def test_a_document_that_does_not_load_it_is_flagged(tmp_path, files):
    write(tmp_path, {"chapters/p.qmd": STEP, **files})
    assert formulas(tmp_path, "chapters/p.qmd") == ["exr-a"]


def test_a_dangling_config_link_is_passed_over(tmp_path):
    write(tmp_path, {"p.qmd": STEP})
    (tmp_path / "_metadata.yml").symlink_to(tmp_path / "gone.yml")
    assert formulas(tmp_path) == ["exr-a"]


def test_an_undefined_id_in_a_formula_the_filter_reads(tmp_path, capsys):
    write(tmp_path, {"p.qmd": "So $x \\text{ by @exr-gone}$.\n",
                     "_quarto.yml": "filters: [math-xrefs.lua]\n"})
    cxt.report(cxt.tree_findings(tmp_path, ["p.qmd"], "site", READER), "site", False)
    out = capsys.readouterr().out
    assert "names an id that nothing defines" in out and "so the formula prints @exr-gone." in out


def test_a_formula_finding_names_the_subfile_and_the_fix(tmp_path, capsys):
    write(tmp_path, {"p.qmd": "{{< include _s.qmd >}}\n", "_s.qmd": STEP})
    cxt.report(cxt.tree_findings(tmp_path, ["p.qmd"], "site", READER), "site", False)
    out = capsys.readouterr().out
    assert out.count("::warning file=_s.qmd,line=10::@exr-a is inside a formula") == 1
    assert "Cite it in the sentence before the formula" in out and "(in p.qmd)" in out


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


def test_a_dropped_filter_is_reported_and_an_older_formula_is_not(repo):
    commit(repo, "raw.qmd", STEP)
    commit(repo, "_quarto.yml", "filters:\n  - math-xrefs.lua\n")
    site = {"CXT_BASE_REF": "HEAD~1", "CXT_FAIL": "true"}
    assert run(repo, **site)[0] == 0
    commit(repo, "_quarto.yml", "filters:\n  - other.lua\n")
    code, out = run(repo, **site)
    assert code == 1 and "file=raw.qmd,line=10::@exr-a is inside a formula" in out
    commit(repo, "raw.qmd", "Intro.\n\n" + STEP)
    assert run(repo, **site)[0] == 0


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


@pytest.mark.parametrize(("opening", "expected"), [
    ("---\n\n", ["exr-a"]),
    ("---\n  \n", ["exr-a"]),
    ("---\ntitle: A\n\n", []),
])
def test_a_page_that_opens_with_a_slide_break_is_read(tmp_path, opening, expected):
    assert ids(tmp_path, **{"hw.qmd": opening + "See @exr-a.\n\n---\n\nMore.\n"}) == expected


def test_an_include_that_opens_with_a_slide_break_is_read(tmp_path):
    assert ids(tmp_path, **{
        "hw.qmd": "{{< include _a.qmd >}}\n\nSee @exr-a.\n",
        "_a.qmd": "---\n\n" + exr("exr-a") + "\n---\n",
    }) == []
