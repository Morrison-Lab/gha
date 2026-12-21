"""Unit tests for check-figure-alt-text.

Covers each kind of finding (an image with empty alt text, an <img> with no
alt, a figure chunk with no fig-alt), what passes beside each (alt text in
the brackets, fig-alt in the attribute block or the chunk, alt="" on a
decorative <img>, a chunk that makes no figure, a non-executable fence, a raw
HTML block, code spans, HTML comments), chunk options read from the header,
the allow pragma and its required reason, diff scoping with moved lines, the
skip-not-fallback guard, and the defaults the action, the reusable workflow
and the script must agree on.

The script's name has hyphens, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_figure_alt_text", _DIR / "check-figure-alt-text.py"
)
assert _spec is not None and _spec.loader is not None
cfa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cfa)

FENCE = "`" * 3
CHUNK_NO_ALT = (f"Text.\n\n{FENCE}{{r}}\n#| label: fig-scatter\n"
                f"#| fig-cap: \"Height against weight.\"\nplot(x, y)\n{FENCE}\n")
CHUNK_ALT = CHUNK_NO_ALT.replace(
    "plot(x, y)", "#| fig-alt: \"Scatter plot rising from left to right.\"\nplot(x, y)")


def test_fig_alt_as_yaml_list_passes():
    src = CHUNK_NO_ALT.replace(
        "plot(x, y)",
        "#| fig-alt:\n#|   - >-\n#|     A rising scatter plot.\n#|   - >-\n"
        "#|     Note: a second panel.\nplot(x, y)")
    assert found(src) == []


def test_fig_alt_block_scalar_passes():
    src = CHUNK_NO_ALT.replace(
        "plot(x, y)", "#| fig-alt: >-\n#|   A rising scatter plot.\nplot(x, y)")
    assert found(src) == []


def test_empty_fig_alt_followed_by_another_key_is_flagged():
    src = CHUNK_NO_ALT.replace("plot(x, y)", "#| fig-alt:\n#| echo: false\nplot(x, y)")
    assert found(src) == [("chunk", 3, 9)]


def test_indented_continuation_of_another_key_does_not_count_as_fig_alt():
    src = CHUNK_NO_ALT.replace(
        "plot(x, y)", "#| fig-subcap:\n#|   - 'fig-alt: x'\nplot(x, y)")
    assert found(src) == [("chunk", 3, 9)]


def found(text: str):
    """(kind, start, end) of each finding, for a document string."""
    return [(f.kind, f.start, f.end) for f in cfa.scan_file(text.split("\n"))]


# -- images ----------------------------------------------------------------------

def test_image_with_empty_alt_is_flagged():
    assert found("![](plot.png)\n") == [("image", 1, 1)]
    assert found("![  ](plot.png){#fig-a}\n") == [("image", 1, 1)]


def test_image_with_alt_in_brackets_passes():
    assert found("![A bar chart of counts.](plot.png)\n") == []


def test_image_with_fig_alt_attribute_passes():
    assert found('![](plot.png){#fig-a fig-alt="Bar chart."}\n') == []
    assert found("![](plot.png){fig-alt='Bar chart.'}\n") == []


def test_empty_fig_alt_attribute_is_flagged():
    assert found('![](plot.png){fig-alt=""}\n') == [("image", 1, 1)]


def test_two_images_on_one_line_are_judged_apart():
    assert found("![ok](a.png) and ![](b.png)\n") == [("image", 1, 1)]
    (f,) = cfa.scan_file(["![ok](a.png) and ![](b.png)"])
    assert "b.png" in f.excerpt


def test_link_is_not_an_image():
    assert found("[](https://example.org)\n") == []


# -- img tags --------------------------------------------------------------------

def test_img_tag_without_alt_is_flagged():
    assert found('<img src="a.png" width="50%">\n') == [("img-tag", 1, 1)]


def test_img_tag_with_alt_passes():
    assert found('<img src="a.png" alt="A map.">\n') == []
    assert found('<IMG SRC="a.png" ALT="A map.">\n') == []


def test_decorative_img_tag_with_empty_alt_passes():
    assert found('<img src="rule.png" alt="">\n') == []


def test_multiline_img_tag_without_alt_is_flagged():
    assert found('<img\n  src="a.png"\n  width="50%">\n') == [("img-tag", 1, 3)]


def test_multiline_img_tag_with_alt_on_later_line_passes():
    assert found('<img src="a.png"\n  alt="A map.">\n') == []


def test_text_after_multiline_img_tag_is_still_read():
    assert found('<img src="a.png"\n  alt="A map."> ![](b.png)\n') == [("image", 2, 2)]


def test_image_attribute_block_spanning_lines_passes():
    src = '![](a.png){fig-alt="A shelf of tokens.\nToken a is red." width="70%"}\n'
    assert found(src) == []


def test_image_attribute_block_spanning_lines_without_fig_alt_is_flagged():
    assert found('![](a.png){width="70%"\n  .center}\n') == [("image", 1, 2)]


def test_data_alt_attribute_is_not_alt():
    assert found('<img src="a.png" data-alt="x">\n') == [("img-tag", 1, 1)]
    assert found('<img src="a.png"\n  x-alt="x">\n') == [("img-tag", 1, 2)]


def test_image_inside_unclosed_img_tag_paragraph_is_read():
    assert found('<img src="a"\nfoo bar\n![](x.png)\n') == [("image", 3, 3)]


def test_unclosed_img_tag_ends_at_blank_line():
    assert found('<img src="a.png"\n\nalt="x" >\n') == []


# -- chunks ----------------------------------------------------------------------

def test_figure_chunk_without_fig_alt_is_flagged():
    assert found(CHUNK_NO_ALT) == [("chunk", 3, 7)]


def test_figure_chunk_with_fig_alt_passes():
    assert found(CHUNK_ALT) == []


def test_fig_alt_dot_spelling_passes():
    assert found(CHUNK_NO_ALT.replace(
        "plot(x, y)", "#| fig.alt: \"Scatter plot.\"\nplot(x, y)")) == []


def test_empty_fig_alt_is_flagged():
    assert found(CHUNK_NO_ALT.replace(
        "plot(x, y)", "#| fig-alt: \"\"\nplot(x, y)")) == [("chunk", 3, 8)]


def test_fig_cap_alone_makes_a_figure_chunk():
    doc = f"{FENCE}{{python}}\n#| fig-cap: \"A histogram.\"\nplt.hist(x)\n{FENCE}\n"
    assert found(doc) == [("chunk", 1, 4)]


def test_chunk_without_figure_label_or_caption_passes():
    doc = f"{FENCE}{{r}}\n#| label: tbl-counts\nknitr::kable(x)\n{FENCE}\n"
    assert found(doc) == []


def test_mermaid_and_dot_option_prefixes():
    mermaid = f"{FENCE}{{mermaid}}\n%%| label: fig-flow\nflowchart LR\n  A --> B\n{FENCE}\n"
    assert found(mermaid) == [("chunk", 1, 5)]
    assert found(mermaid.replace(
        "flowchart", "%%| fig-alt: \"A flowchart from A to B.\"\nflowchart")) == []
    dot = f"{FENCE}{{dot}}\n//| label: fig-graph\ndigraph {{ a -> b }}\n{FENCE}\n"
    assert found(dot) == [("chunk", 1, 4)]


def test_header_options():
    assert found(f"{FENCE}{{r fig-a}}\nplot(x)\n{FENCE}\n") == [("chunk", 1, 3)]
    assert found(f"{FENCE}{{r fig-a, fig.alt=\"A plot.\"}}\nplot(x)\n{FENCE}\n") == []
    assert found(f"{FENCE}{{r fig.cap=\"A, with comma.\"}}\nplot(x)\n{FENCE}\n") \
        == [("chunk", 1, 3)]
    assert found(f"{FENCE}{{r tbl-a}}\nkable(x)\n{FENCE}\n") == []


def test_chunk_excerpt_names_the_label():
    (f,) = cfa.scan_file(CHUNK_NO_ALT.split("\n"))
    assert f.excerpt == "fig-scatter"
    assert "fig-scatter" in cfa.format_message(f)
    assert "WCAG 2.1 SC 1.1.1" in cfa.format_message(f)


# -- what is not read ------------------------------------------------------------

def test_image_in_plain_fence_is_not_read():
    assert found(f"{FENCE}markdown\n![](plot.png)\n{FENCE}\n") == []


def test_img_in_raw_html_block_is_not_read():
    assert found(f"{FENCE}{{=html}}\n<img src=\"a.png\">\n{FENCE}\n") == []


def test_longer_fence_holds_a_shorter_one():
    doc = f"````markdown\n{FENCE}{{r fig-a}}\nplot(x)\n{FENCE}\n![](a.png)\n````\n"
    assert found(doc) == []


def test_image_in_code_span_or_comment_is_not_read():
    assert found("Write `![](plot.png)` for an image.\n") == []
    assert found("<!-- ![](plot.png) -->\n") == []
    assert found("<!--\n![](plot.png)\n-->\n") == []


def test_image_after_fence_closes_is_read():
    doc = f"{FENCE}\ncode\n{FENCE}\n![](a.png)\n"
    assert found(doc) == [("image", 4, 4)]


# -- allow pragma ----------------------------------------------------------------

def test_allow_pragma_with_reason_exempts():
    assert found("<!-- check-figure-alt-text: allow: decorative rule -->\n![](rule.png)\n") == []
    assert found("![](rule.png) <!-- check-figure-alt-text: allow: decorative -->\n") == []
    pragma = "<!-- check-figure-alt-text: allow: logo, described in text -->\n"
    assert found(pragma + CHUNK_NO_ALT.replace("Text.\n\n", "")) == []


def test_allow_pragma_without_reason_exempts_nothing():
    assert found("<!-- check-figure-alt-text: allow: -->\n![](rule.png)\n") \
        == [("image", 2, 2)]


def test_allow_pragma_two_lines_up_does_not_reach():
    assert found("<!-- check-figure-alt-text: allow: decorative -->\n\n![](a.png)\n") \
        == [("image", 3, 3)]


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
    return cfa.run_check(base, cfa.DEFAULT_GLOBS.split(), [], False)


def test_untouched_figure_is_grandfathered(repo):
    _commit(repo, "old.qmd", CHUNK_NO_ALT)
    _write(repo, "old.qmd", CHUNK_NO_ALT + "\nA new paragraph.\n")
    report = _run("HEAD")
    assert not report.skipped and report.findings == []


def test_editing_a_chunk_line_flags_the_chunk(repo):
    _commit(repo, "old.qmd", CHUNK_NO_ALT)
    _write(repo, "old.qmd", CHUNK_NO_ALT.replace("plot(x, y)", "plot(y, x)"))
    assert [(p, f.start) for p, f in _run("HEAD").findings] == [("old.qmd", 3)]


def test_new_image_is_flagged(repo):
    _commit(repo, "old.md", "Intro.\n")
    _write(repo, "old.md", "Intro.\n\n![](a.png)\n")
    assert [(p, f.start) for p, f in _run("HEAD").findings] == [("old.md", 3)]


def test_adding_fig_alt_clears_the_chunk(repo):
    _commit(repo, "old.qmd", CHUNK_NO_ALT)
    _write(repo, "old.qmd", CHUNK_ALT)
    assert _run("HEAD").findings == []


def test_moving_an_image_does_not_flag_it(repo):
    _commit(repo, "a.qmd", "Intro.\n\n![](a.png)\n")
    _write(repo, "a.qmd", "Intro.\n")
    _write(repo, "b.qmd", "![](a.png)\n")
    assert _run("HEAD").findings == []


def test_no_base_ref_skips_instead_of_scanning_the_tree(repo):
    _commit(repo, "old.qmd", CHUNK_NO_ALT)
    assert _run("").skipped


def test_unresolvable_base_ref_skips(repo):
    _commit(repo, "old.qmd", CHUNK_NO_ALT)
    assert _run("no-such-ref").skipped


def test_whole_tree_flags_every_figure(repo):
    _commit(repo, "old.qmd", CHUNK_NO_ALT)
    _commit(repo, "sub/_part.Rmd", "![](a.png)\n")
    _commit(repo, "notes.txt", "![](a.png)\n")
    report = cfa.run_check("", cfa.DEFAULT_GLOBS.split(), [], True)
    assert [(p, f.start) for p, f in report.findings] == [
        ("old.qmd", 3), ("sub/_part.Rmd", 1)]
    assert report.files == 2


def test_paths_ignore_is_honoured(repo):
    _commit(repo, "old.qmd", CHUNK_NO_ALT)
    ignores = cfa.diffscope.compile_ignores(["old.qmd"])
    assert cfa.run_check("", cfa.DEFAULT_GLOBS.split(), ignores, True).findings == []


# -- defaults agree across script, action and workflow ----------------------

def test_defaults_agree_across_script_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-figure-alt-text.yml").read_text(encoding="utf-8")
    assert cfa._DEFAULT_FAIL is True
    assert "default: 'true'" in action.split("  fail:")[1].split("runs:")[0]
    assert "default: true" in workflow.split("      fail:")[1].split("jobs:")[0]
    assert f"default: '{cfa.DEFAULT_GLOBS}'" in action
    assert f"default: '{cfa.DEFAULT_GLOBS}'" in workflow
    for name in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL"):
        assert f"CFA_{name}" in action


def test_main_exit_codes(repo, monkeypatch):
    _commit(repo, "old.qmd", CHUNK_NO_ALT)
    monkeypatch.setenv("CFA_WHOLE_TREE", "true")
    assert cfa.main() == 1
    monkeypatch.setenv("CFA_FAIL", "false")
    assert cfa.main() == 0
