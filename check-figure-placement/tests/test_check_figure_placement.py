"""Unit tests for check-figure-placement.

Covers the two findings (uncited, unnested), what is exempt, diff scoping,
the skip-not-fallback guard, and the warn-only default the action, the
reusable workflow and the script must agree on.
"""

import importlib.util
import subprocess
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_figure_placement", _DIR / "check-figure-placement.py"
)
assert _spec is not None and _spec.loader is not None
fpl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fpl)


def messages(text: str, keep=None):
    found, _ = fpl.scan_file(text.split("\n"), keep)
    return [(fig.ident, msg.split(" Fix")[0]) for fig, msg in found]


CITED = "See @fig-a.\n\n::: {#fig-a}\n![](a.png)\n:::\n"


def test_cited_figure_is_clean():
    assert messages(CITED) == []


def test_uncited_figure_is_flagged():
    got = messages("::: {#fig-a}\n![](a.png)\n:::\n")
    assert got == [("fig-a", "Figure fig-a is never cited.")]


def test_citation_inside_the_figure_does_not_count():
    assert len(messages("::: {#fig-a}\n![See @fig-a](a.png)\n:::\n")) == 1


def test_link_citation_counts():
    assert messages("See [the plot](#fig-a).\n\n::: {#fig-a}\n![](a.png)\n:::\n") == []


def test_prefix_of_another_id_does_not_count():
    assert len(messages("See @fig-ab.\n\n::: {#fig-a}\n![](a.png)\n:::\n")) == 1


def test_chunk_label_is_a_figure():
    text = "See @fig-p.\n\n```{r}\n#| label: fig-p\nplot(1)\n```\n"
    assert messages(text) == []
    assert len(messages("```{r}\n#| label: fig-p\nplot(1)\n```\n")) == 1


def test_inline_image_id_is_a_figure():
    assert len(messages("![cap](a.png){#fig-i}\n")) == 1


UNNESTED = (
    "See @fig-a.\n\n::: {#exm-a}\nCompute.\n:::\n\n"
    "::: {#fig-a}\n![](a.png)\n:::\n"
)


def test_figure_after_example_div_is_unnested():
    got = messages(UNNESTED)
    assert got == [("fig-a", "Figure fig-a sits directly after an example or "
                    "exercise div instead of inside it.")]


def test_figure_inside_example_div_is_clean():
    text = "See @fig-a.\n\n::: {#exm-a}\nCompute.\n\n::: {#fig-a}\n![](a.png)\n:::\n:::\n"
    assert messages(text) == []


def test_figure_inside_solution_div_is_clean():
    text = "See @fig-a.\n\n::: {#sol-a}\nAnswer.\n\n```{r}\n#| label: fig-a\nplot(1)\n```\n:::\n"
    assert messages(text) == []


def test_shared_figure_after_prose_is_clean():
    text = "See @fig-a.\n\nBoth examples use it.\n\n::: {#fig-a}\n![](a.png)\n:::\n"
    assert messages(text) == []


def test_figure_after_non_example_div_is_clean():
    text = "See @fig-a.\n\n::: {#def-a}\nTerm.\n:::\n\n::: {#fig-a}\n![](a.png)\n:::\n"
    assert messages(text) == []


def test_allow_comment_exempts_both_findings():
    text = UNNESTED.replace("![](a.png)", "![](a.png) <!-- figure-placement: allow -->")
    assert messages(text) == []


def test_figure_in_code_fence_or_comment_is_not_counted():
    assert messages("```\n::: {#fig-a}\n:::\n```\n") == []
    assert messages("<!-- ::: {#fig-a} -->\n") == []


def test_chunk_the_page_only_shows_is_not_counted():
    body = "#| label: fig-p\nplot(1)\n"
    assert messages("````markdown\n```{{r}}\n" + body + "```\n````\n") == []
    assert messages("````markdown\n```{r}\n" + body + "```\n````\n") == []
    assert messages("```{{r}}\n" + body + "```\n") == []
    assert messages("```r\n" + body + "```\n") == []


def test_a_chunk_after_a_shown_one_is_still_counted():
    shown = "```{{r}}\n#| label: fig-p\nplot(1)\n```\n\n"
    run = "``` {python}\n#| label: fig-q\nplot(1)\n```\n"
    assert [i for i, _ in messages(shown + run)] == ["fig-q"]


def test_diff_scope_only_reports_touched_figures():
    text = "::: {#fig-a}\n![](a.png)\n:::\n\n::: {#fig-b}\n![](b.png)\n:::\n"
    assert [i for i, _ in messages(text, keep={6})] == ["fig-b"]
    assert messages(text, keep={4}) == []


EXAMPLE = "::: {#exm-a}\nSee @fig-a.\n:::\n"
FIGURE = "::: {#fig-a}\n![](a.png)\n:::\n"


def test_figure_cited_only_by_an_earlier_example_is_unnested():
    found = messages(EXAMPLE + "\n{{< slidebreak >}}\n\n" + FIGURE)
    assert [m for _, m in found] == [
        "Figure fig-a is cited only inside one example or exercise div, but sits after it."]


def test_figure_also_cited_elsewhere_is_clean():
    other = EXAMPLE.replace("exm-a", "exm-b")
    for more in (other, "Prose cites @fig-a.\n"):
        assert messages(EXAMPLE + more + "\nProse.\n\n" + FIGURE) == []


def test_figure_before_the_example_that_cites_it_is_clean():
    assert messages("Prose.\n\n" + FIGURE + "\n" + EXAMPLE) == []


def site(tmp_path, monkeypatch, files, edit=None, ignore=()):
    """Run the check over ``files``, diffing ``edit`` against them when given."""
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    def write(contents):
        for name, text in contents.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            if text is None:
                (tmp_path / name).unlink()
                continue
            (tmp_path / name).write_bytes(text if isinstance(text, bytes) else text.encode())
        git("add", "-A")
        git("commit", "-qm", "x")

    tmp_path.mkdir(exist_ok=True)
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    write(files)
    if edit:
        write(edit)
    report = fpl.run_check("HEAD~1" if edit else "", ["*.qmd"],
                           fpl.diffscope.compile_ignores(list(ignore)), not edit)
    assert not report.skipped
    return [(rel, line, msg.split(" Fix")[0]) for rel, line, msg in report.findings]


def test_citation_in_the_including_subfile_counts(tmp_path, monkeypatch):
    """gha#2529: the example subfile cites the figure subfile it includes."""
    assert site(tmp_path, monkeypatch, {
        "chapters/page.qmd": "{{< include _sub/_exm-a.qmd >}}\n",
        "chapters/_sub/_exm-a.qmd":
            "::: {#exm-a}\nAs @fig-a shows.\n\n{{< include _sub/_fig-a.qmd >}}\n:::\n",
        "chapters/_sub/_fig-a.qmd": FIGURE,
    }) == []


def test_figure_included_after_its_example_is_flagged(tmp_path, monkeypatch):
    """gha#2001: the page includes the example, then its figure."""
    page = ("{{< include _sub/_exm-a.qmd >}}\n\n{{< slidebreak >}}\n\n"
            "{{< include _sub/_fig-a.qmd >}}\n")
    found = site(tmp_path, monkeypatch, {"index.qmd": "Hello.\n"}, {
        "page.qmd": page, "_sub/_exm-a.qmd": EXAMPLE, "_sub/_fig-a.qmd": FIGURE})
    assert found == [("_sub/_fig-a.qmd", 1, "Figure fig-a is cited only inside one "
                      "example or exercise div, but sits after it.")]


def test_each_page_that_includes_a_figure_must_cite_it(tmp_path, monkeypatch):
    include = "{{< include _fig-a.qmd >}}\n"
    found = site(tmp_path, monkeypatch, {
        "a.qmd": "See @fig-a.\n\n" + include, "b.qmd": include, "_fig-a.qmd": FIGURE})
    assert found == [("_fig-a.qmd", 1, "Figure fig-a is never cited.")]


def test_added_include_line_puts_its_figure_in_scope(tmp_path, monkeypatch):
    files = {"page.qmd": "Prose.\n", "_fig-a.qmd": FIGURE, "_fig-b.qmd": FIGURE.replace("fig-a", "fig-b")}
    found = site(tmp_path, monkeypatch, files,
                 {"page.qmd": "Prose.\n\n{{< include _fig-a.qmd >}}\n"})
    assert found == [("_fig-a.qmd", 1, "Figure fig-a is never cited.")]


SPLIT = {"page.qmd": "Prose.\n\n{{< include _fig-a.qmd >}}\n", "_fig-a.qmd": FIGURE}
UNCITED = [("_fig-a.qmd", 1, "Figure fig-a is never cited.")]


def test_uncited_figure_split_into_its_own_subfile_passes(tmp_path, monkeypatch):
    assert site(tmp_path, monkeypatch, {"page.qmd": "Prose.\n\n" + FIGURE}, SPLIT) == []


def test_uncited_figure_moved_to_another_page_passes(tmp_path, monkeypatch):
    files = {"page.qmd": "Prose.\n", "old.qmd": "Prose.\n\n" + FIGURE}
    assert site(tmp_path, monkeypatch, files, {**SPLIT, "old.qmd": "Prose.\n"}) == []


def test_figure_changed_while_it_moves_is_flagged(tmp_path, monkeypatch):
    files = {"page.qmd": "Prose.\n\n" + FIGURE.replace("a.png", "old.png")}
    assert site(tmp_path, monkeypatch, files, SPLIT) == UNCITED


def test_figure_parted_from_its_citation_is_flagged(tmp_path, monkeypatch):
    files = {"page.qmd": "Prose.\n", "old.qmd": "See @fig-a.\n\n" + FIGURE}
    assert site(tmp_path, monkeypatch, files, {**SPLIT, "old.qmd": "See @fig-a.\n"}) == UNCITED


def test_uncited_figure_that_a_second_page_takes_in_is_flagged(tmp_path, monkeypatch):
    files = {"old.qmd": SPLIT["page.qmd"], "_fig-a.qmd": FIGURE, "page.qmd": "Prose.\n"}
    assert site(tmp_path, monkeypatch, files, {"page.qmd": SPLIT["page.qmd"]}) == UNCITED


def test_inline_figure_moved_away_from_its_citation_is_flagged(tmp_path, monkeypatch):
    files = {"page.qmd": "Prose.\n", "old.qmd": "See @fig-a.\n\n" + FIGURE}
    after = {"page.qmd": "Prose.\n\n" + FIGURE, "old.qmd": "See it.\n"}
    assert site(tmp_path, monkeypatch, files, after) == [("page.qmd", 3, "Figure fig-a is never cited.")]


def test_another_figure_with_the_same_id_does_not_hide_a_finding(tmp_path, monkeypatch):
    other = FIGURE.replace("a.png", "b.png")
    files = {"page.qmd": "See @fig-a.\n\n" + FIGURE, "old.qmd": "Prose.\n\n" + other}
    assert site(tmp_path, monkeypatch, files, {**SPLIT, "old.qmd": "See @fig-a.\n\n" + other}) == UNCITED


def test_uncited_figure_split_from_a_subfile_no_page_includes_passes(tmp_path, monkeypatch):
    files = {"_page.qmd": "Prose.\n\n" + FIGURE}
    after = {"_page.qmd": SPLIT["page.qmd"], "_fig-a.qmd": FIGURE}
    assert site(tmp_path, monkeypatch, files, after) == []


def test_two_uncited_uses_on_a_page_count_as_one_page(tmp_path, monkeypatch):
    files = {"page.qmd": "Prose.\n\n" + FIGURE + "\nText.\n\n" + FIGURE, "old.qmd": "Prose.\n"}
    after = {**SPLIT, "old.qmd": SPLIT["page.qmd"]}
    assert site(tmp_path, monkeypatch, files, after) == UNCITED


def test_citing_a_figure_on_one_page_does_not_hide_it_on_another(tmp_path, monkeypatch):
    files = {**SPLIT, "other.qmd": "Prose.\n"}
    after = {"page.qmd": "See @fig-a.\n\n{{< include _fig-a.qmd >}}\n", "other.qmd": SPLIT["page.qmd"]}
    assert site(tmp_path, monkeypatch, files, after) == UNCITED


def test_a_whole_tree_run_with_a_base_reports_old_findings(tmp_path, monkeypatch):
    assert site(tmp_path, monkeypatch, SPLIT, {"other.qmd": "Prose.\n"}) == []
    report = fpl.run_check("HEAD~1", ["page.qmd"], [], True)
    assert [(rel, line) for rel, line, _ in report.findings] == [UNCITED[0][:2]]


def test_a_draft_that_had_the_finding_does_not_hide_it_on_a_page(tmp_path, monkeypatch):
    files = {"_draft.qmd": "Prose.\n\n" + FIGURE, "page.qmd": "Prose.\n"}
    after = {**SPLIT, "_draft.qmd": SPLIT["page.qmd"]}
    assert site(tmp_path, monkeypatch, files, after) == UNCITED


def test_uncited_figure_moved_off_the_site_passes(tmp_path, monkeypatch):
    files = {"page.qmd": "Prose.\n\n" + FIGURE}
    assert site(tmp_path, monkeypatch, files, {"page.qmd": "Prose.\n", "_out.qmd": FIGURE}) == []


def test_untouched_figure_on_a_touched_page_is_not_reported(tmp_path, monkeypatch):
    files = {"page.qmd": "Prose.\n\n{{< include _fig-a.qmd >}}\n", "_fig-a.qmd": FIGURE}
    assert site(tmp_path, monkeypatch, files,
                {"page.qmd": "New prose.\n\n{{< include _fig-a.qmd >}}\n"}) == []


def test_subfile_no_page_includes_is_read_alone(tmp_path, monkeypatch):
    found = site(tmp_path, monkeypatch, {"page.qmd": "Prose.\n", "_fig-a.qmd": FIGURE})
    assert found == [("_fig-a.qmd", 1, "Figure fig-a is never cited.")]


def test_citation_in_code_or_a_comment_does_not_count():
    figure = "\n::: {#fig-a}\n![](a.png)\n:::\n"
    for hidden in ("<!-- See @fig-a. -->\n", "<!--\nSee @fig-a.\n-->\n",
                   "```\nSee @fig-a.\n```\n", "Write `@fig-a` to cite it.\n"):
        assert len(messages(hidden + figure)) == 1, hidden


def test_subfile_included_only_by_an_unrendered_subfile(tmp_path, monkeypatch):
    """The citing subfile is on no page, but it still discusses the figure."""
    assert site(tmp_path, monkeypatch, {
        "page.qmd": "Prose.\n", "_fig-a.qmd": FIGURE,
        "_exm-a.qmd": "::: {#exm-a}\nSee @fig-a.\n\n{{< include _fig-a.qmd >}}\n:::\n"}) == []


def test_subfiles_that_include_each_other_are_still_read(tmp_path, monkeypatch):
    found = site(tmp_path, monkeypatch, {
        "page.qmd": "Prose.\n", "_fig-a.qmd": FIGURE + "\n{{< include _b.qmd >}}\n",
        "_b.qmd": "{{< include _fig-a.qmd >}}\n"})
    assert found == [("_fig-a.qmd", 1, "Figure fig-a is never cited.")]


def test_ignored_page_does_not_judge_the_figures_it_includes(tmp_path, monkeypatch):
    include = "{{< include _fig-a.qmd >}}\n"
    only = {"drafts/b.qmd": "{{< include /_fig-a.qmd >}}\n", "_quarto.yml": "", "_fig-a.qmd": FIGURE}
    assert len(site(tmp_path / "x", monkeypatch, only)) == 1
    assert site(tmp_path / "y", monkeypatch, only, ignore=["drafts/**"]) == []
    both = {**only, "a.qmd": "See @fig-a.\n\n" + include}
    assert site(tmp_path / "z", monkeypatch, both, ignore=["drafts/**"]) == []


def test_unreadable_page_does_not_stop_the_check(tmp_path, monkeypatch):
    """A page that is not UTF-8, and an include that names a directory."""
    found = site(tmp_path, monkeypatch, {
        "latin.qmd": b"na\xefve\n", "dir.qmd": "{{< include sub >}}\n",
        "sub/_fig-a.qmd": FIGURE})
    assert found == [("sub/_fig-a.qmd", 1, "Figure fig-a is never cited.")]


def test_line_numbers_are_those_git_reports(tmp_path, monkeypatch):
    found = site(tmp_path, monkeypatch, {"page.qmd": "a\x0cb\u2028c\n\n" + FIGURE})
    assert [line for _, line, _ in found] == [3]


def test_figure_through_a_subfile_of_only_include_lines(tmp_path, monkeypatch):
    files = {"page.qmd": "See @fig-a.\n\n{{< include _wrap.qmd >}}\n",
             "_wrap.qmd": "{{< include _fig-a.qmd >}}\n", "_fig-a.qmd": FIGURE}
    assert site(tmp_path / "whole", monkeypatch, files) == []
    assert site(tmp_path / "diff", monkeypatch, {**files, "_wrap.qmd": "Soon.\n"},
                {"_wrap.qmd": files["_wrap.qmd"]}) == []


def test_touched_figure_is_read_in_its_untouched_outer_subfile(tmp_path, monkeypatch):
    files = {"page.qmd": "Prose.\n", "_fig-a.qmd": FIGURE,
             "_exm-a.qmd": "::: {#exm-a}\nSee @fig-a.\n\n{{< include _fig-a.qmd >}}\n:::\n"}
    assert site(tmp_path, monkeypatch, files,
                {"_fig-a.qmd": FIGURE.replace("a.png", "b.png")}) == []


def test_renamed_subfile_does_not_sweep_in_its_figures(tmp_path, monkeypatch):
    section = "A section.\n\nWith text.\n\n" + FIGURE
    assert site(tmp_path, monkeypatch,
                {"page.qmd": "{{< include _sec.qmd >}}\n", "_sec.qmd": section},
                {"page.qmd": "{{< include _section.qmd >}}\n", "_section.qmd": section,
                 "_sec.qmd": None}) == []


def test_include_inside_a_code_block_is_not_expanded(tmp_path):
    """A fence closes only on its own mark, so an inner one changes nothing."""
    (tmp_path / "_a.qmd").write_text("A.\n")
    include = "{{< include _a.qmd >}}\n"
    for fence, inner in (("~~~", ""), ("````", "```\n"), ("~~~", "```\n")):
        page = tmp_path / "page.qmd"
        page.write_text(f"{fence}\n{inner}{include}{fence}\n{include}")
        read = [(text, src.name) for text, src, _, _ in fpl.bdg.expand_traced(page)]
        assert read[-3:] == [(include.strip(), "page.qmd"), (fence, "page.qmd"),
                             ("A.", "_a.qmd")], (fence, inner)


def test_unclosed_comment_does_not_hide_later_figures():
    assert len(messages("Text.\n<!-- todo\n\n::: {#fig-a}\n![](a.png)\n:::\n")) == 1


def test_no_base_ref_skips_instead_of_scanning():
    report = fpl.run_check("", ["*.qmd"], [], False)
    assert report.skipped and report.findings == []


def test_defaults_agree_across_script_action_and_workflow():
    assert fpl._DEFAULT_FAIL is True
    action = (_DIR / "action.yml").read_text()
    assert "default: 'true'" in action.split("fail:")[1]
    wf = (_DIR.parent / ".github" / "workflows" / "check-figure-placement.yml").read_text()
    assert "default: true" in wf.split("      fail:")[1]
