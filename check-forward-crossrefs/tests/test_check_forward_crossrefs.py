"""Unit tests for check-forward-crossrefs.

Covers the same-page rule (an exercise citing a table further down, a
citation inside the div's own content, a citation of an earlier label), the
reading-order rule (a citation of a later page's label, a plain mention of a
term defined later, a term defined earlier, a one-word term, a term a prior
site defines, the allow pragma), include expansion with subfile line numbers,
diff scoping (a moved definition is reported, an untouched use is not), the
skip-not-fallback guard, and the defaults the action, the reusable workflow
and the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_forward_crossrefs", _DIR / "check-forward-crossrefs.py"
)
assert _spec is not None and _spec.loader is not None
cfx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cfx)

PREFIXES = set(cfx.DEFAULT_DIV_PREFIXES.split())


def write_site(root: Path, pages: dict, order=None) -> None:
    """Write pages (name -> text) and a sidebar listing them in `order`."""
    for name, text in pages.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    names = order or [n for n in pages if not Path(n).name.startswith("_")]
    config = {"website": {"sidebar": {"contents": names}}}
    (root / "_quarto-website.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    (root / "_quarto.yml").write_text("project:\n  type: website\n", encoding="utf-8")


def scan(root: Path, monkeypatch, **kw):
    monkeypatch.chdir(root)
    args = dict(base_ref="", whole_tree=True, config="_quarto-website.yml",
                ignores=[], prefixes=PREFIXES, mentions=True, prior_dirs=[])
    args.update(kw)
    return cfx.run_check(**args)


EXR_BEFORE_TABLE = """---
title: One
---

::: {#exr-vocab}
Use @tbl-words to name each word.
:::

| a | b |
|---|---|
| 1 | 2 |

: Words {#tbl-words}
"""

DEF_PAGE = """---
title: Two
---

::: {#def-training-data}
#### Training data
The **training data** are the observations a model is fit to.
:::
"""


# -- same page -----------------------------------------------------------------

def test_exercise_citing_a_later_table_is_flagged(tmp_path, monkeypatch):
    write_site(tmp_path, {"one.qmd": EXR_BEFORE_TABLE})
    report = scan(tmp_path, monkeypatch)
    assert [(f.source, f.number) for f in report.findings] == [("one.qmd", 6)]
    assert "@tbl-words" in report.findings[0].message


@pytest.mark.parametrize("link", ["[Table](/one.qmd#tbl-words)",
                                  "[Table](one.qmd#tbl-words)",
                                  "[Table](#tbl-words)"])
def test_link_to_a_later_table_on_the_same_page_is_flagged(tmp_path, monkeypatch, link):
    write_site(tmp_path, {"one.qmd": EXR_BEFORE_TABLE.replace("@tbl-words", link)})
    report = scan(tmp_path, monkeypatch)
    assert [(f.source, f.number) for f in report.findings] == [("one.qmd", 6)]


def test_exercise_after_its_table_is_clean(tmp_path, monkeypatch):
    text = EXR_BEFORE_TABLE.replace("::: {#exr-vocab}\nUse @tbl-words to name each word.\n:::\n", "")
    text += "\n::: {#exr-vocab}\nUse @tbl-words to name each word.\n:::\n"
    write_site(tmp_path, {"one.qmd": text})
    assert scan(tmp_path, monkeypatch).findings == []


def test_label_inside_the_div_is_not_forward(tmp_path, monkeypatch):
    text = ("::: {#exm-x}\nSee @fig-x.\n\n![A plot](x.svg){#fig-x}\n:::\n")
    write_site(tmp_path, {"one.qmd": text})
    assert scan(tmp_path, monkeypatch, mentions=False).findings == []


@pytest.mark.parametrize("target", ["#def-risk",
                                    "https://morrison-lab.github.io/lds/risk.html#def-risk"])
def test_a_link_target_in_a_formula_is_not_a_definition(tmp_path, monkeypatch, target):
    text = ("::: {#sol-x}\nUse [risk](#def-risk).\n:::\n\n"
            "$$\nx = 1 \\quad \\text{(\\href{%s}{risk})}\n$$ {#eq-x}\n" % target)
    write_site(tmp_path, {"one.qmd": text})
    assert scan(tmp_path, monkeypatch, mentions=False).findings == []


def test_prose_outside_the_listed_divs_is_not_same_page_checked(tmp_path, monkeypatch):
    text = "As @fig-x shows below.\n\n![A plot](x.svg){#fig-x}\n"
    write_site(tmp_path, {"one.qmd": text})
    assert scan(tmp_path, monkeypatch).findings == []


def test_chunk_label_counts_as_a_definition(tmp_path, monkeypatch):
    fence = "`" * 3
    text = (f"::: {{#exr-plot}}\nRead @fig-plot.\n:::\n\n{fence}{{r}}\n"
            f"#| label: fig-plot\nplot(1)\n{fence}\n")
    write_site(tmp_path, {"one.qmd": text})
    assert len(scan(tmp_path, monkeypatch).findings) == 1


def test_a_custom_div_prefix_is_matched_as_a_label(tmp_path, monkeypatch):
    text = ("::: {#ex-first}\nUse @ex-second.\n:::\n\n"
            "::: {#ex-second}\nA later example.\n:::\n")
    write_site(tmp_path, {"one.qmd": text})
    cfx.compile_label_res({"ex"})
    try:
        found = scan(tmp_path, monkeypatch, prefixes={"ex"}, mentions=False).findings
    finally:
        cfx.compile_label_res()
    assert [(f.source, f.number) for f in found] == [("one.qmd", 2)]


# -- reading order -------------------------------------------------------------

def test_citing_a_later_page_is_flagged(tmp_path, monkeypatch):
    one = "---\ntitle: One\n---\n\nAs @def-training-data says.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    found = scan(tmp_path, monkeypatch, mentions=False).findings
    assert [(f.source, f.number, f.def_source) for f in found] == [("one.qmd", 5, "two.qmd")]


@pytest.mark.parametrize("link", ["[training data](two.qmd#def-training-data)",
                                  "[training data](#def-training-data)"])
def test_linking_a_later_pages_unique_label_is_flagged(tmp_path, monkeypatch, link):
    one = f"---\ntitle: One\n---\n\nSee {link}.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    found = scan(tmp_path, monkeypatch, mentions=False).findings
    assert [(f.source, f.number, f.def_source) for f in found] == [("one.qmd", 5, "two.qmd")]


def test_citing_an_earlier_page_is_clean(tmp_path, monkeypatch):
    two = "---\ntitle: Two\n---\n\nAs @def-training-data says.\n"
    write_site(tmp_path, {"one.qmd": DEF_PAGE, "two.qmd": two})
    assert scan(tmp_path, monkeypatch).findings == []


def test_plain_mention_of_a_later_term_is_flagged(tmp_path, monkeypatch):
    one = "---\ntitle: One\n---\n\nWe split off some training data.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    found = scan(tmp_path, monkeypatch).findings
    assert [(f.source, f.number) for f in found] == [("one.qmd", 5)]
    assert '"training data"' in found[0].message


def test_mention_above_the_definition_on_its_page_is_flagged(tmp_path, monkeypatch):
    text = DEF_PAGE.replace("---\n\n", "---\n\nFirst we gather training data.\n\n", 1)
    write_site(tmp_path, {"two.qmd": text})
    found = scan(tmp_path, monkeypatch).findings
    assert len(found) == 1 and "further down this page" in found[0].message


def test_mention_after_the_definition_is_clean(tmp_path, monkeypatch):
    two = "---\ntitle: Two\n---\n\nWe split off some training data.\n"
    write_site(tmp_path, {"one.qmd": DEF_PAGE, "two.qmd": two})
    assert scan(tmp_path, monkeypatch).findings == []


@pytest.mark.parametrize("target, page, other", [
    ("../bar/index.qmd", "foo/index.qmd", True),
    ("index.qmd", "foo/index.qmd", False),
    ("../foo/index.qmd", "foo/index.qmd", False),
    ("", "foo/index.qmd", False),
    ("/foo/index.qmd", "foo/index.qmd", False),
    ("/bar/index.qmd", "foo/index.qmd", True),
])
def test_pages_are_compared_by_path_not_basename(target, page, other):
    assert cfx.names_other_page(target, page) is other


def test_a_link_to_a_same_named_page_elsewhere_is_another_page(tmp_path, monkeypatch):
    foo = ("::: {#exr-x}\nUse [the table](../bar/index.qmd#tbl-words).\n:::\n\n"
           "| a |\n|---|\n| 1 |\n\n: Words {#tbl-words}\n")
    bar = "| a |\n|---|\n| 1 |\n\n: Words {#tbl-words}\n"
    write_site(tmp_path, {"foo/index.qmd": foo, "bar/index.qmd": bar})
    # The link names bar's table, which is not further down foo's page.
    assert scan(tmp_path, monkeypatch, mentions=False).findings == []


def test_a_definition_div_left_open_still_defines_its_term(tmp_path, monkeypatch):
    lines = [cfx.Line("::: {#def-x}", "::: {#def-x}", "one.qmd", 1),
             cfx.Line("Text.", "Text.", "one.qmd", 2)]
    assert cfx.def_spans(lines) == {"def-x": (0, 1)}


def test_one_word_terms_are_not_matched_by_default(tmp_path, monkeypatch):
    defs = "::: {#def-label}\nA **label** is an output.\n:::\n"
    one = "Each point gets a label.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": defs})
    assert scan(tmp_path, monkeypatch).findings == []
    assert len(scan(tmp_path, monkeypatch, min_words=1).findings) == 1


def test_a_term_a_prior_site_defines_is_introduced(tmp_path, monkeypatch):
    prior = tmp_path / "prior"
    prior.mkdir()
    (prior / "p.qmd").write_text(DEF_PAGE, encoding="utf-8")
    site = tmp_path / "site"
    one = "We split off some training data.\n"
    write_site(site, {"one.qmd": one, "two.qmd": DEF_PAGE})
    assert scan(site, monkeypatch, prior_dirs=[str(prior)]).findings == []


def test_allow_pragma_with_a_reason_exempts(tmp_path, monkeypatch):
    one = ("We split off some training data. "
           "<!-- check-forward-crossrefs: allow: a preview of the next page -->\n")
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    assert scan(tmp_path, monkeypatch).findings == []


def test_mention_in_a_link_or_code_is_not_a_mention(tmp_path, monkeypatch):
    one = "See [training data](two.qmd) and `training data`.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    assert scan(tmp_path, monkeypatch).findings == []


@pytest.mark.parametrize("target", ["https://example.org/sds/data.html", "//example.org/x.html"])
def test_link_to_another_site_is_not_a_citation(target, tmp_path, monkeypatch):
    one = f"See [their table]({target}#tbl-counts).\n"
    two = "| a |\n|---|\n| 1 |\n\n: Counts {#tbl-counts}\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": two})
    assert scan(tmp_path, monkeypatch).findings == []


def test_includes_report_the_subfile_line(tmp_path, monkeypatch):
    one = "---\ntitle: One\n---\n\n{{< include _sub/_use.qmd >}}\n"
    write_site(tmp_path, {"one.qmd": one, "_sub/_use.qmd": "Intro.\n\nSome training data.\n",
                          "two.qmd": DEF_PAGE}, order=["one.qmd", "two.qmd"])
    found = scan(tmp_path, monkeypatch).findings
    assert [(f.source, f.number) for f in found] == [("_sub/_use.qmd", 3)]


def test_fragment_terms_are_not_matched():
    assert not cfx.content_word_ends("of the")
    assert cfx.content_word_ends("training data")


# -- diff scope ----------------------------------------------------------------

def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",  # phi-allow
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})  # phi-allow


def test_moving_a_definition_later_reports_the_untouched_use(tmp_path, monkeypatch):
    one = "---\ntitle: One\n---\n\nWe split off some training data.\n"
    zero = "---\ntitle: Zero\n---\n\nIntro.\n"
    write_site(tmp_path, {"zero.qmd": zero + "\n" + DEF_PAGE.split("---\n", 2)[2],
                          "one.qmd": one, "two.qmd": "---\ntitle: Two\n---\n"},
               order=["zero.qmd", "one.qmd", "two.qmd"])
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    assert scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD").findings == []
    (tmp_path / "zero.qmd").write_text(zero, encoding="utf-8")
    (tmp_path / "two.qmd").write_text(DEF_PAGE, encoding="utf-8")
    git(tmp_path, "commit", "-qam", "move the definition to page two")
    found = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings
    assert [(f.source, f.number) for f in found] == [("one.qmd", 5)]


def test_untouched_forward_reference_is_not_reported(tmp_path, monkeypatch):
    one = "---\ntitle: One\n---\n\nWe split off some training data.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    (tmp_path / "three.qmd").write_text("Unrelated.\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "unrelated")
    assert scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings == []


def test_added_mention_after_an_untouched_one_is_reported(tmp_path, monkeypatch):
    one = "---\ntitle: One\n---\n\nWe split off some training data.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    (tmp_path / "one.qmd").write_text(one + "\nLater, the training data shrink.\n", encoding="utf-8")
    git(tmp_path, "commit", "-qam", "add a second mention")
    found = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings
    assert [(f.source, f.number) for f in found] == [("one.qmd", 7)]


DEF_SUB = """::: {#def-training-data}
#### Training data
The **training data** are the observations a model is fit to.
:::
"""


def _commit_base(root: Path) -> None:
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")


def test_moving_an_include_line_reports_the_stranded_use(tmp_path, monkeypatch):
    # The lds pages are spines of includes, so a move is one include line moving.
    inc = "{{< include _sub/_def.qmd >}}\n"
    write_site(tmp_path, {"zero.qmd": "---\ntitle: Zero\n---\n\n" + inc,
                          "one.qmd": "---\ntitle: One\n---\n\nWe split off some training data.\n",
                          "two.qmd": "---\ntitle: Two\n---\n",
                          "_sub/_def.qmd": DEF_SUB},
               order=["zero.qmd", "one.qmd", "two.qmd"])
    _commit_base(tmp_path)
    (tmp_path / "zero.qmd").write_text("---\ntitle: Zero\n---\n", encoding="utf-8")
    (tmp_path / "two.qmd").write_text("---\ntitle: Two\n---\n\n" + inc, encoding="utf-8")
    git(tmp_path, "commit", "-qam", "move the include to page two")
    found = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings
    assert [(f.source, f.number) for f in found] == [("one.qmd", 5)]


def test_renaming_a_subfile_reports_nothing_new(tmp_path, monkeypatch):
    # The base already had this forward reference, and a rename does not change the reading order.
    write_site(tmp_path, {"one.qmd": "---\ntitle: One\n---\n\n{{< include _sub/_use.qmd >}}\n",
                          "_sub/_use.qmd": "Some training data.\n",
                          "two.qmd": DEF_PAGE}, order=["one.qmd", "two.qmd"])
    _commit_base(tmp_path)
    git(tmp_path, "mv", "_sub/_use.qmd", "_sub/_uses.qmd")
    (tmp_path / "one.qmd").write_text("---\ntitle: One\n---\n\n{{< include _sub/_uses.qmd >}}\n",
                                      encoding="utf-8")
    git(tmp_path, "commit", "-qam", "rename the subfile")
    assert scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings == []
    # Control: the same tree read whole does have the finding.
    assert [(f.source, f.number) for f in scan(tmp_path, monkeypatch).findings] == [("_sub/_uses.qmd", 1)]


def test_reordering_the_sidebar_reports_only_new_findings(tmp_path, monkeypatch):
    one = "---\ntitle: One\n---\n\nWe split off some training data.\n"
    old = "---\ntitle: Old\n---\n\nSome test error.\n"
    err = "::: {#def-test-error}\n#### Test error\nThe **test error** is the error on new data.\n:::\n"
    write_site(tmp_path, {"old.qmd": old, "one.qmd": one, "two.qmd": DEF_PAGE, "err.qmd": err},
               order=["old.qmd", "two.qmd", "one.qmd", "err.qmd"])
    _commit_base(tmp_path)
    write_site(tmp_path, {}, order=["old.qmd", "one.qmd", "two.qmd", "err.qmd"])
    git(tmp_path, "commit", "-qam", "move page two after page one")
    report = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1")
    # The test-error mention on old.qmd was a forward reference before the change too.
    assert [(f.source, f.number) for f in report.findings] == [("one.qmd", 5)]


def test_a_config_edit_that_keeps_the_order_reports_nothing(tmp_path, monkeypatch):
    old = "---\ntitle: Old\n---\n\nSome training data.\n"
    write_site(tmp_path, {"old.qmd": old, "two.qmd": DEF_PAGE})
    _commit_base(tmp_path)
    with open(tmp_path / "_quarto-website.yml", "a", encoding="utf-8") as fh:
        fh.write("format:\n  html:\n    toc: true\n")
    git(tmp_path, "commit", "-qam", "turn on the table of contents")
    report = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1")
    assert report.findings == [] and not report.skipped
    assert len(scan(tmp_path, monkeypatch).findings) == 1  # control


def test_editing_a_term_inside_its_definition_reports_old_mentions(tmp_path, monkeypatch):
    one = "---\ntitle: One\n---\n\nWe hold out a training set.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    _commit_base(tmp_path)
    renamed = DEF_PAGE.replace("Training data", "Training set").replace(
        "**training data** are", "**training set** is")
    (tmp_path / "two.qmd").write_text(renamed, encoding="utf-8")
    git(tmp_path, "commit", "-qam", "rename the term in place")
    found = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings
    assert [(f.source, f.number) for f in found] == [("one.qmd", 5)]


def test_deleting_an_earlier_include_reports_the_stranded_use(tmp_path, monkeypatch):
    # Only lines are deleted: the earlier copy of the definition goes, and the later one stays.
    inc = "{{< include _sub/_def.qmd >}}\n"
    write_site(tmp_path, {"zero.qmd": "---\ntitle: Zero\n---\n\n" + inc,
                          "one.qmd": "---\ntitle: One\n---\n\nWe split off some training data.\n",
                          "two.qmd": "---\ntitle: Two\n---\n\n" + inc,
                          "_sub/_def.qmd": DEF_SUB},
               order=["zero.qmd", "one.qmd", "two.qmd"])
    _commit_base(tmp_path)
    (tmp_path / "zero.qmd").write_text("---\ntitle: Zero\n---\n", encoding="utf-8")
    git(tmp_path, "commit", "-qam", "drop the earlier include")
    found = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings
    assert [(f.source, f.number) for f in found] == [("one.qmd", 5)]


def test_the_base_reads_includes_from_a_submodule(tmp_path, monkeypatch):
    # The archive of the base holds a submodule as an empty directory; the
    # check links it to the checkout's copy, or the base would lack the
    # definition and an old forward reference would read as new.
    mod = tmp_path / "mod"
    mod.mkdir()
    (mod / "_def.qmd").write_text(DEF_SUB, encoding="utf-8")
    _commit_base(mod)
    site = tmp_path / "site"
    write_site(site, {"one.qmd": "---\ntitle: One\n---\n\nWe split off some training data.\n",
                      "two.qmd": "---\ntitle: Two\n---\n\n{{< include mod/_def.qmd >}}\n"},
               order=["one.qmd", "two.qmd"])
    git(site, "init", "-q")
    git(site, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(mod), "mod")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "base")
    (site / "three.qmd").write_text("Unrelated.\n", encoding="utf-8")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "unrelated")
    assert scan(site, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings == []
    assert len(scan(site, monkeypatch).findings) == 1  # control: the forward reference exists


def test_an_unreadable_base_skips(tmp_path, monkeypatch):
    write_site(tmp_path, {"one.qmd": EXR_BEFORE_TABLE})
    _commit_base(tmp_path)
    report = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="no-such-ref")
    assert report.skipped and report.findings == []


def test_a_base_with_no_sidebar_skips(tmp_path, monkeypatch):
    # The base keeps its sidebar in another file, so it lists no pages under this config.
    one = "---\ntitle: One\n---\n\nWe split off some training data.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    (tmp_path / "_quarto-website.yml").rename(tmp_path / "_quarto-site.yml")
    _commit_base(tmp_path)
    git(tmp_path, "mv", "_quarto-site.yml", "_quarto-website.yml")
    git(tmp_path, "commit", "-qm", "rename the sidebar config")
    report = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1")
    assert report.findings == [] and report.skipped
    assert len(scan(tmp_path, monkeypatch).findings) == 1  # control


def test_an_export_ignored_path_is_read_at_the_base(tmp_path, monkeypatch):
    write_site(tmp_path, {"one.qmd": "---\ntitle: One\n---\n\n{{< include _sub/_use.qmd >}}\n",
                          "_sub/_use.qmd": "Some training data.\n",
                          "two.qmd": DEF_PAGE}, order=["one.qmd", "two.qmd"])
    (tmp_path / ".gitattributes").write_text("_sub/** export-ignore\n", encoding="utf-8")
    _commit_base(tmp_path)
    (tmp_path / "three.qmd").write_text("Unrelated.\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "unrelated")
    assert scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings == []


def test_a_symlink_out_of_the_tree_reads_the_checkouts_target(tmp_path, monkeypatch):
    site = tmp_path / "site"
    write_site(site, {"one.qmd": "---\ntitle: One\n---\n\nWe split off some training data.\n",
                      "two.qmd": DEF_PAGE})
    os.symlink("/etc", site / "etc-link")
    os.symlink("../outside", site / "up-link")
    os.symlink(".", site / "self-link")
    os.symlink("loop-link", site / "loop-link")
    _commit_base(site)
    (site / "three.qmd").write_text("Unrelated.\n", encoding="utf-8")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "unrelated")
    report = scan(site, monkeypatch, whole_tree=False, base_ref="HEAD~1")
    assert report.findings == [] and not report.skipped
    snap = cfx.basetree.base_snapshot("HEAD~1", tmp_path / "snap")
    assert snap is not None and (snap / "self-link").is_symlink()
    # /etc exists on this machine, so the base links to the directory the checkout reaches.
    assert (snap / "etc-link").resolve() == Path("/etc").resolve()
    # ../outside resolves to nothing in the checkout, so it is left out.
    assert not (snap / "up-link").is_symlink()
    # A link to itself stays inside the tree and is copied as it is, without raising.
    assert os.readlink(snap / "loop-link") == "loop-link"


def test_an_include_through_an_outside_symlink_is_not_new(tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "_ext.qmd").write_text("See @thm-later for this.\n", encoding="utf-8")
    site = tmp_path / "site"
    later = "---\ntitle: B\n---\n\n::: {#thm-later}\n## Later\nA result.\n:::\n"
    write_site(site, {"a.qmd": "---\ntitle: A\n---\n\n{{< include ext/_ext.qmd >}}\n",
                      "b.qmd": later}, order=["a.qmd", "b.qmd"])
    os.symlink(str(outside), site / "ext")
    _commit_base(site)
    (site / "b.qmd").write_text(later + "\nUnrelated edit.\n", encoding="utf-8")
    git(site, "commit", "-qam", "unrelated")
    report = scan(site, monkeypatch, whole_tree=False, base_ref="HEAD~1")
    assert report.findings == [] and not report.skipped


def test_an_outside_symlink_replaced_by_a_file_reports_the_files_findings(tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "_ext.qmd").write_text("Nothing here.\n", encoding="utf-8")
    site = tmp_path / "site"
    later = "---\ntitle: B\n---\n\n::: {#thm-later}\n## Later\nA result.\n:::\n"
    write_site(site, {"a.qmd": "---\ntitle: A\n---\n\n{{< include ext/_ext.qmd >}}\n",
                      "b.qmd": later}, order=["a.qmd", "b.qmd"])
    os.symlink(str(outside), site / "ext")
    _commit_base(site)
    (site / "ext").unlink()
    (site / "ext").mkdir()
    (site / "ext" / "_ext.qmd").write_text("See @thm-later for this.\n", encoding="utf-8")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "replace the link with a file")
    report = scan(site, monkeypatch, whole_tree=False, base_ref="HEAD~1")
    assert [f.key[2] for f in report.findings] == ["thm-later"]
    # The base link keeps its own outside target, not the checkout's new directory.
    snap = cfx.basetree.base_snapshot("HEAD~1", tmp_path / "snap")
    assert snap is not None and (snap / "ext").resolve() == outside.resolve()


def test_an_absolute_symlink_into_the_tree_reads_the_base_copy(tmp_path, monkeypatch):
    site = tmp_path / "site"
    later = "---\ntitle: B\n---\n\n::: {#thm-later}\n## Later\nA result.\n:::\n"
    write_site(site, {"a.qmd": "---\ntitle: A\n---\n\n{{< include ext/_ext.qmd >}}\n",
                      "b.qmd": later, "real/_ext.qmd": "Nothing here.\n"},
               order=["a.qmd", "b.qmd"])
    os.symlink(str((site / "real").resolve()), site / "ext")
    _commit_base(site)
    (site / "real" / "_ext.qmd").write_text("See @thm-later for this.\n", encoding="utf-8")
    git(site, "commit", "-qam", "edit through the link")
    report = scan(site, monkeypatch, whole_tree=False, base_ref="HEAD~1")
    assert [f.key[2] for f in report.findings] == ["thm-later"]
    # scan() moved into the site, which base_snapshot reads as the checkout.
    snap = cfx.basetree.base_snapshot("HEAD~1", tmp_path / "snap")
    assert snap is not None
    assert (snap / "ext").resolve() == (snap / "real").resolve()
    assert (snap / "ext" / "_ext.qmd").read_text(encoding="utf-8") == "Nothing here.\n"


@pytest.mark.parametrize("absolute", [True, False])
def test_an_outside_symlink_retargeted_outside_reports_the_new_targets_findings(
        absolute, tmp_path, monkeypatch):
    out1, out2 = tmp_path / "out1", tmp_path / "out2"
    out1.mkdir()
    out2.mkdir()
    (out1 / "_ext.qmd").write_text("Nothing here.\n", encoding="utf-8")
    (out2 / "_ext.qmd").write_text("See @thm-later for this.\n", encoding="utf-8")
    site = tmp_path / "site"
    later = "---\ntitle: B\n---\n\n::: {#thm-later}\n## Later\nA result.\n:::\n"
    write_site(site, {"a.qmd": "---\ntitle: A\n---\n\n{{< include ext/_ext.qmd >}}\n",
                      "b.qmd": later}, order=["a.qmd", "b.qmd"])
    os.symlink(str(out1) if absolute else "../out1", site / "ext")
    _commit_base(site)
    (site / "ext").unlink()
    os.symlink(str(out2) if absolute else "../out2", site / "ext")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "point the link at another directory")
    report = scan(site, monkeypatch, whole_tree=False, base_ref="HEAD~1")
    assert [f.key[2] for f in report.findings] == ["thm-later"]


def test_a_submodule_replaced_by_files_reports_the_files_findings(tmp_path, monkeypatch):
    mod = tmp_path / "mod"
    mod.mkdir()
    (mod / "_ext.qmd").write_text("Nothing here.\n", encoding="utf-8")
    _commit_base(mod)
    site = tmp_path / "site"
    later = "---\ntitle: B\n---\n\n::: {#thm-later}\n## Later\nA result.\n:::\n"
    write_site(site, {"a.qmd": "---\ntitle: A\n---\n\n{{< include mod/_ext.qmd >}}\n",
                      "b.qmd": later}, order=["a.qmd", "b.qmd"])
    git(site, "init", "-q")
    git(site, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(mod), "mod")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "base")
    git(site, "rm", "-q", "--cached", "mod")
    (site / ".gitmodules").unlink()
    shutil.rmtree(site / "mod")
    (site / "mod").mkdir()
    (site / "mod" / "_ext.qmd").write_text("See @thm-later for this.\n", encoding="utf-8")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "vendor the submodule's files")
    report = scan(site, monkeypatch, whole_tree=False, base_ref="HEAD~1")
    assert [f.key[2] for f in report.findings] == ["thm-later"]


def test_main_names_the_include_lines_of_a_finding(tmp_path, monkeypatch, capsys):
    later = "---\ntitle: B\n---\n\n::: {#thm-later}\n## Later\nA result.\n:::\n"
    write_site(tmp_path, {"a.qmd": "---\ntitle: A\n---\n\n{{< include _ext.qmd >}}\n",
                          "_ext.qmd": "See @thm-later for this.\n", "b.qmd": later},
               order=["a.qmd", "b.qmd"])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CFX_WHOLE_TREE", "true")
    assert cfx.main() == 0
    out = capsys.readouterr().out
    assert "file=_ext.qmd,line=1::" in out
    assert "(This line is included through a.qmd:5.)" in out


def test_a_malformed_sidebar_config_fails_with_a_clear_error(tmp_path, monkeypatch, capsys):
    (tmp_path / "_quarto-website.yml").write_text("website: [unclosed\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CFX_WHOLE_TREE", "true")
    with pytest.raises(SystemExit) as exc:
        cfx.main()
    assert exc.value.code == 2
    assert "::error::cannot parse" in capsys.readouterr().out


def test_a_page_that_opens_with_an_include_keeps_its_own_name(tmp_path, monkeypatch):
    text = ("{{< include _intro.qmd >}}\n\n::: {#exr-a}\nUse [the table](a.qmd#tbl-data).\n:::\n\n"
            "::: {#exr-b}\nUse [the table](#tbl-data).\n:::\n\n"
            "| a | b |\n|---|---|\n| 1 | 2 |\n\n: Data {#tbl-data}\n")
    write_site(tmp_path, {"a.qmd": text, "_intro.qmd": "Intro.\n"}, order=["a.qmd"])
    found = scan(tmp_path, monkeypatch, mentions=False).findings
    assert sorted(f.number for f in found if f.source == "a.qmd") == [4, 8]


def test_a_short_closing_fence_closes_a_long_div(tmp_path, monkeypatch):
    # Pandoc ends the div at the ":::" line, so the table below is outside it.
    text = ("::::: {#exr-a}\nUse @tbl-w.\n:::\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
            ": Words {#tbl-w}\n")
    write_site(tmp_path, {"one.qmd": text})
    assert [f.number for f in scan(tmp_path, monkeypatch, mentions=False).findings] == [2]


def test_a_copied_use_line_reports_the_copy(tmp_path, monkeypatch):
    zero = "---\ntitle: Zero\n---\n\nIntro.\n"
    one = "---\ntitle: One\n---\n\nSome training data.\n"
    write_site(tmp_path, {"zero.qmd": zero, "one.qmd": one, "two.qmd": DEF_PAGE},
               order=["zero.qmd", "one.qmd", "two.qmd"])
    _commit_base(tmp_path)
    (tmp_path / "zero.qmd").write_text(zero + "\nSome training data.\n", encoding="utf-8")
    git(tmp_path, "commit", "-qam", "copy the sentence to page zero")
    found = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="HEAD~1").findings
    assert [(f.source, f.number) for f in found] == [("zero.qmd", 7)]


def test_whole_tree_reports_a_term_once_per_page(tmp_path, monkeypatch):
    one = "Some training data.\n\nMore training data.\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    assert [f.number for f in scan(tmp_path, monkeypatch).findings] == [1]


def test_no_base_ref_skips(tmp_path, monkeypatch):
    write_site(tmp_path, {"one.qmd": EXR_BEFORE_TABLE})
    report = scan(tmp_path, monkeypatch, whole_tree=False, base_ref="")
    assert report.skipped and report.findings == []


def test_no_sidebar_skips(tmp_path, monkeypatch):
    (tmp_path / "one.qmd").write_text(EXR_BEFORE_TABLE, encoding="utf-8")
    assert scan(tmp_path, monkeypatch).skipped


@pytest.mark.parametrize("bundled, config, warns", [
    ("", "", True),
    ("true", "", False),
    ("true", "other.yml", True),  # a config the caller named is expected to be there
])
def test_a_missing_sidebar_warns_except_in_the_bundle(tmp_path, monkeypatch, capsys, bundled, config, warns):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CFX_BASE_REF", "HEAD^1")
    monkeypatch.setenv("CFX_CONFIG", config)
    monkeypatch.setenv("CONTENT_CHECKS_BUNDLE", bundled)
    monkeypatch.setenv("CFX_PRIOR_REPOS", "lab/one")
    monkeypatch.setattr(cfx.priorsites, "clone_sites", None)  # nothing is cloned without a sidebar
    assert cfx.main() == 0
    out = capsys.readouterr().out
    assert "Skipping the forward-reference check" in out
    assert out.startswith("::warning::") is warns


def test_an_unreadable_base_warns_in_the_bundle_too(tmp_path, monkeypatch, capsys):
    write_site(tmp_path, {"one.qmd": EXR_BEFORE_TABLE})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CFX_BASE_REF", "no-such-ref")
    monkeypatch.setenv("CONTENT_CHECKS_BUNDLE", "true")
    assert cfx.main() == 0
    assert "::warning::Skipping" in capsys.readouterr().out


# -- prior-repos (gha#2473) ----------------------------------------------------

def test_a_term_a_cloned_site_defines_is_already_introduced(tmp_path, monkeypatch, capsys):
    site = tmp_path / "site"
    write_site(site, {"one.qmd": "Some training data.\n", "two.qmd": DEF_PAGE})
    asked = []

    def clone(repos, parent):
        asked.extend(repos)
        (parent / "mds").mkdir()
        (parent / "mds" / "data.qmd").write_text(DEF_PAGE, encoding="utf-8")
        return [str(parent / "mds")]

    monkeypatch.setattr(cfx.priorsites, "clone_sites", clone)
    monkeypatch.chdir(site)
    monkeypatch.setenv("CFX_WHOLE_TREE", "true")
    monkeypatch.setenv("CFX_FAIL", "true")
    monkeypatch.setenv("CFX_PRIOR_REPOS", "lab/mds lab/pds")
    assert cfx.main() == 0, capsys.readouterr().out
    assert asked == ["lab/mds", "lab/pds"]


def test_a_bad_prior_repo_fails_with_a_clear_error(tmp_path, monkeypatch, capsys):
    write_site(tmp_path, {"one.qmd": EXR_BEFORE_TABLE})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CFX_WHOLE_TREE", "true")
    monkeypatch.setenv("CFX_PRIOR_REPOS", "mds")
    assert cfx.main() == 2
    assert "::error::prior-repos entry 'mds' is not owner/name" in capsys.readouterr().out


# -- defaults ------------------------------------------------------------------

def test_defaults_agree():
    action = yaml.safe_load((_DIR / "action.yml").read_text(encoding="utf-8"))["inputs"]
    workflow = yaml.safe_load(
        (_DIR.parent / ".github/workflows/check-forward-crossrefs.yml").read_text(encoding="utf-8"))
    wf = workflow[True]["workflow_call"]["inputs"]
    assert action["div-prefixes"]["default"] == wf["div-prefixes"]["default"] == cfx.DEFAULT_DIV_PREFIXES
    assert action["config"]["default"] == wf["config"]["default"] == cfx.DEFAULT_CONFIG
    assert action["fail"]["default"] == "false" and wf["fail"]["default"] is False
    assert action["mention-min-words"]["default"] == wf["mention-min-words"]["default"] == "2"
    step = workflow["jobs"]["check-forward-crossrefs"]["steps"][-1]
    assert step["with"]["prior-repos"] == "${{ inputs.prior-repos }}"
    assert set(step["with"]) - {"base-ref"} <= set(wf)


@pytest.mark.parametrize("value", ["", "2"])
def test_main_reads_min_words(value, tmp_path, monkeypatch):
    write_site(tmp_path, {"one.qmd": EXR_BEFORE_TABLE})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CFX_WHOLE_TREE", "true")
    monkeypatch.setenv("CFX_MENTION_MIN_WORDS", value)
    assert cfx.main() == 0


@pytest.mark.parametrize("value", ["x", "0", "-1", "1.5", "²"])
def test_main_refuses_a_bad_min_words(value, tmp_path, monkeypatch, capsys):
    write_site(tmp_path, {"one.qmd": EXR_BEFORE_TABLE})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CFX_WHOLE_TREE", "true")
    monkeypatch.setenv("CFX_MENTION_MIN_WORDS", value)
    assert cfx.main() == 2
    assert "::error::mention-min-words" in capsys.readouterr().out


# -- Links to a later course (gha#2561) ----------------------------------------

@pytest.mark.parametrize("text", [
    "The [noise](https://morrison-lab.github.io/sds/model-validation.html#def-noise) is small.",
    "The [noise](@sds:def-noise) is small.",
    "By @sds:def-noise, it is small.",
    "See [the site](https://morrison-lab.github.io/sds/).",
    "See <https://morrison-lab.github.io/sds>.",
    "See https://morrison-lab.github.io/sds.",
    "See [it](http://Morrison-Lab.github.io/sds?q=1).",
    "::: {.callout-note}\n## Further reading\n\nOld.\n:::\n\nSee @sds:def-noise.",
    "::: {#exm-a}\nSee [it](https://morrison-lab.github.io/sds/x.html).\n:::",
    "## Further reading\n\nOld.\n\n## Noise\n\nSee @sds:def-noise.",
])
def test_a_link_to_a_later_site_is_flagged(tmp_path, monkeypatch, text):
    write_site(tmp_path, {"a.qmd": text + "\n"})
    report = scan(tmp_path, monkeypatch, whole_tree=True, later_sites=["sds"])
    assert len(report.findings) == 1
    assert "later in the course sequence (sds)" in report.findings[0].message


@pytest.mark.parametrize("text", [
    "See [it](https://morrison-lab.github.io/mds/x.html) and @mds:def-x.",
    "See [it](https://morrison-lab.github.io/sdsx/x.html).",
    "Mail x@sds:9 about `@sds:def-noise`.",
    "::: {.reading}\nSee @sds:def-noise.\n:::",
    "::: videos\n- [it](https://morrison-lab.github.io/sds/x.html)\n:::",
    "## Further reading {.unnumbered}\n\n### Books\n\nSee @sds:def-noise.",
    "See @sds:def-noise. <!-- check-forward-crossrefs: allow: names the later course -->",
])
def test_these_links_are_not(tmp_path, monkeypatch, text):
    write_site(tmp_path, {"a.qmd": text + "\n"})
    assert scan(tmp_path, monkeypatch, whole_tree=True, later_sites=["sds"]).findings == []


def test_a_later_site_may_be_a_base_url(tmp_path, monkeypatch):
    write_site(tmp_path, {"a.qmd": "See [it](https://example.org/next/p.html).\n"})
    report = scan(tmp_path, monkeypatch, whole_tree=True, later_sites=["https://example.org/next/"])
    assert len(report.findings) == 1
    assert scan(tmp_path, monkeypatch, whole_tree=True).findings == []


def test_only_a_new_link_to_a_later_site_is_reported(tmp_path, monkeypatch):
    write_site(tmp_path, {"a.qmd": "See @sds:def-old.\n"})
    _commit_base(tmp_path)
    write_site(tmp_path, {"a.qmd": "See @sds:def-old.\n\nSee @sds:def-new.\n"})
    git(tmp_path, "commit", "-aqm", "change")
    report = scan(tmp_path, monkeypatch, base_ref="HEAD~1", whole_tree=False, later_sites=["sds"])
    assert [f.key[2] for f in report.findings] == ["@sds:def-new"]


# -- A label this page has already defined (gha#3034) -------------------------

OWN = "::: {#def-training-set}\n## Training Set\nThe rows we fit on.\n:::\n\n"


def defined_here(tmp_path, monkeypatch, text, **files):
    write_site(tmp_path, {"a.qmd": text + "\n", **files})
    report = scan(tmp_path, monkeypatch, whole_tree=True, mentions=False)
    return [f.key[2] for f in report.findings if f.key[0] == "defined-here"]


@pytest.mark.parametrize("text", [
    OWN + "Split off a [training set](@sds:def-training-set).",
    OWN + "Split off a [training set](https://morrison-lab.github.io/sds/x.html#def-training-set).",
    OWN + "::: {#exm-a}\nBy @sds:def-training-set, it is random.\n:::",
    "{{< include _own.qmd >}}\n\nSplit off a [training set](@sds:def-training-set).",
])
def test_a_link_past_the_pages_own_definition_is_flagged(tmp_path, monkeypatch, text):
    assert defined_here(tmp_path, monkeypatch, text, **{"_own.qmd": OWN}) == ["sds:def-training-set"]


@pytest.mark.parametrize("text", [
    "Split off a [training set](@sds:def-training-set).\n\n" + OWN,
    OWN + "Hold out a [test set](@sds:def-test-set).",
    OWN + "Split off a [training set](@def-training-set).",
    OWN.replace("The rows", "As in @sds:def-training-set, the rows")
    + "Split off a [training set](@sds:def-training-set).",
    "The [[training set](@sds:def-training-set)]{#def-training-set} is random.\n\nSee @sds:def-training-set.",
    OWN + "::: {.reading}\nSee @sds:def-training-set.\n:::",
    OWN + "The statistics notes define the same set:\nthe [training set](@sds:def-training-set).",
    OWN + "Mail `@sds:def-training-set`.",
    OWN + "By @sds:def-training-set. <!-- check-forward-crossrefs: allow: compares the two -->",
])
def test_these_links_pass(tmp_path, monkeypatch, text):
    assert defined_here(tmp_path, monkeypatch, text) == []


def test_another_pages_definition_does_not_count(tmp_path, monkeypatch):
    write_site(tmp_path, {"a.qmd": OWN, "b.qmd": "See @sds:def-training-set.\n"}, order=["a.qmd", "b.qmd"])
    report = scan(tmp_path, monkeypatch, whole_tree=True, mentions=False)
    assert report.findings == []


def test_a_full_address_on_this_site_passes(tmp_path, monkeypatch):
    text = OWN + r"$$x \\href{https://morrison-lab.github.io/lds/a.html#def-training-set}{y}$$"
    assert defined_here(tmp_path, monkeypatch, text) == ["lds:def-training-set"]
    config = tmp_path / "_quarto-website.yml"
    config.write_text(config.read_text(encoding="utf-8")
                      + "\nsite-url: &url https://morrison-lab.github.io/lds/\n", encoding="utf-8")
    report = scan(tmp_path, monkeypatch, whole_tree=True, mentions=False)
    assert report.findings == []


def test_only_a_new_link_past_the_definition_is_reported(tmp_path, monkeypatch):
    write_site(tmp_path, {"a.qmd": OWN + "Old @sds:def-training-set.\n"})
    _commit_base(tmp_path)
    write_site(tmp_path, {"a.qmd": OWN + "Old @sds:def-training-set.\n\nNew @sds:def-training-set.\n"})
    git(tmp_path, "commit", "-aqm", "change")
    report = scan(tmp_path, monkeypatch, base_ref="HEAD~1", whole_tree=False, mentions=False)
    assert [f.key[1] for f in report.findings] == ["New @sds:def-training-set."]


@pytest.mark.parametrize("attrs, lines", [
    ('{#fig-a fig-alt="A box for\nthe training data\nand a model."}', []),
    ('{#fig-a fig-alt="A box for the training data."}', []),
    ('{#fig-a fig-alt="A box for\na model."}\nThe training data come first.', [7]),
])
def test_a_term_in_an_images_attributes_is_not_a_mention(tmp_path, monkeypatch, attrs, lines):
    # gha#3281: the later lines of a multi-line fig-alt were read as prose.
    one = f"---\ntitle: One\n---\n\n![Boxes](a.png){attrs}\n"
    write_site(tmp_path, {"one.qmd": one, "two.qmd": DEF_PAGE})
    assert [f.number for f in scan(tmp_path, monkeypatch).findings] == lines
