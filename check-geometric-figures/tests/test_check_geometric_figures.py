"""Unit tests for check-geometric-figures: the claim vocabulary, what counts
as a nearby figure, the exemption, paragraph dedupe, math and code skipping."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_geometric_figures", _DIR / "check-geometric-figures.py")
assert _spec is not None and _spec.loader is not None
geo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(geo)

CLAIM = "The loss term has elliptical contours.\n"


def missing(text, window=40, keep=None):
    return geo.check_lines(text.split("\n"), keep, window)[0]


def test_resolve_include_tries_each_ancestor_then_the_root(tmp_path, monkeypatch):
    # Quarto resolves a nested include from the top-level page, which sits in
    # the subfile's directory or an ancestor of it (gha#2264).
    monkeypatch.chdir(tmp_path)
    (tmp_path / "chapters/_subfiles").mkdir(parents=True)
    (tmp_path / "chapters/_subfiles/_b.qmd").write_text("b\n")
    (tmp_path / "_root.qmd").write_text("r\n")
    assert geo.resolve_include("chapters/_subfiles/_a.qmd",
                               "_subfiles/_b.qmd") == "chapters/_subfiles/_b.qmd"
    assert geo.resolve_include("chapters/_subfiles/_a.qmd",
                               "_root.qmd") == "_root.qmd"
    # Nothing on disk: the nearest candidate, as before.
    assert geo.resolve_include("chapters/_subfiles/_a.qmd",
                               "_nope.qmd") == "chapters/_subfiles/_nope.qmd"


def test_resolve_include_stops_at_the_root_of_an_absolute_path(tmp_path, monkeypatch):
    # "/" is its own parent, so the ancestor walk must stop there.
    monkeypatch.chdir(tmp_path)
    assert geo.resolve_include("/x/y/_a.qmd", "_nope.qmd") == "/x/y/_nope.qmd"


def test_resolve_include_follows_a_symlink_to_the_tracked_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mds").symlink_to(".")
    (tmp_path / "_subfiles").mkdir()
    (tmp_path / "_subfiles/_d.qmd").write_text("d\n")
    assert geo.resolve_include("_subfiles/_s.qmd",
                               "mds/_subfiles/_d.qmd") == "_subfiles/_d.qmd"


def test_claim_without_figure_is_flagged():
    assert missing(CLAIM) == [1]


def test_circular_contours_flagged():
    assert missing("The penalty has circular contours centered at 0.") == [1]


def test_figure_reference_nearby_pairs_the_claim():
    assert missing(CLAIM + "See @fig-contours.\n") == []


def test_image_and_fig_include_count():
    assert missing(CLAIM + "\n![Contours](a.png)\n") == []
    assert missing(CLAIM + "\n{{< include _fig-x.qmd >}}\n") == []
    assert missing("{{< include _subfiles/r/_fig-x.qmd >}}\n\n" + CLAIM) == []


def test_figure_chunk_counts():
    assert missing(CLAIM + "\n```{r}\n#| label: fig-c\nplot(1)\n```\n") == []


def test_far_figure_does_not_count():
    far = CLAIM + "\n" * 60 + "![Far](a.png)\n"
    assert missing(far) == [1]
    assert missing(far, window=100) == []


def test_figure_in_enclosing_div_counts_beyond_window():
    text = "::: {#exm-a}\n" + CLAIM + "\n" * 60 + "![x](a.png)\n:::\n"
    assert missing(text) == []


def test_exemption_requires_reason():
    assert missing(CLAIM + "<!-- no-figure: a single number -->\n") == []
    assert missing(CLAIM + "<!-- no-figure: -->\n") == [1]


def test_one_finding_per_paragraph():
    text = "Contours are ellipses.\nThey are circular here.\n\nAnother circle.\n"
    assert missing(text) == [1, 4]


def test_math_code_and_comments_are_not_claims():
    text = "$\\text{contour}$ is math.\n```r\n# ellipse\n```\n<!-- circle -->\n"
    assert missing(text) == []


def test_an_include_path_is_not_a_claim():
    text = "{{< include /mds/_subfiles/la/_thm-hyperplane-graph.qmd >}}\n"
    assert missing(text) == []
    assert missing(text + "A hyperplane splits the space.\n") == [2]


def test_ordinary_algebra_words_are_not_claims():
    assert missing("The function is convex and the angle is small.\n") == []


def test_keep_limits_to_added_lines():
    assert missing(CLAIM, keep={5}) == []
    assert missing(CLAIM, keep={1}) == [1]


# --- Geometric definitions: the next example needs a figure ---------------

DEF = ("::: {#def-pr-curve}\n\n#### Precision-recall curve\n\n"
       "The **precision-recall curve** plots recall against precision.\n\n:::\n")
EXM_TABLE = "::: {#exm-pr-curve}\n\n#### A curve\n\nA table.\n\n:::\n"
EXM_FIG = "::: {#exm-pr-curve}\n\n#### A curve\n\n![Curve](a.png)\n\n:::\n"


def def_findings(files, wanted=None):
    corpus = {k: v.split("\n") for k, v in files.items()}
    return geo.check_definitions(corpus, wanted)[0]


def test_geometric_definition_needs_example_figure_same_file():
    assert len(def_findings({"a.qmd": DEF + "\n" + EXM_TABLE})) == 1
    assert def_findings({"a.qmd": DEF + "\n" + EXM_FIG}) == []


def test_example_no_figure_pragma_does_not_exempt_the_definition():
    exm = EXM_TABLE.replace("A table.", "<!-- no-figure: a table -->\nA table.")
    assert len(def_findings({"a.qmd": DEF + "\n" + exm})) == 1


def test_definition_pragma_exempts():
    d = DEF.replace("plots", "<!-- no-figure: nothing to draw -->\nplots")
    assert def_findings({"a.qmd": d + "\n" + EXM_TABLE}) == []


def test_non_geometric_definition_is_ignored():
    d = DEF.replace("Precision-recall curve", "Precision").replace(
        "precision-recall curve", "precision")
    assert def_findings({"a.qmd": d + "\n" + EXM_TABLE}) == []


def test_all_mode_checks_a_non_geometric_definition():
    """Ezra, 2026-12-01: every definition is followed by a figured example."""
    d = DEF.replace("Precision-recall curve", "Precision").replace(
        "precision-recall curve", "precision")
    corpus = {"a.qmd": (d + "\n" + EXM_TABLE).split("\n")}
    found, seen = geo.check_definitions(corpus, None, True)
    assert seen == 1 and len(found) == 1
    assert "Definition def-pr-curve is followed" in found[0][2]
    corpus = {"a.qmd": (d + "\n" + EXM_FIG).split("\n")}
    assert geo.check_definitions(corpus, None, True)[0] == []


def test_all_mode_keeps_the_geometric_wording_for_a_geometric_term():
    corpus = {"a.qmd": (DEF + "\n" + EXM_TABLE).split("\n")}
    found, _ = geo.check_definitions(corpus, None, True)
    assert "geometric term (\"curve\")" in found[0][2]


def test_main_reads_the_definitions_mode(tmp_path, monkeypatch, capsys):
    import subprocess
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")  # phi-allow: synthetic test address
    git("config", "user.name", "t")
    d = DEF.replace("Precision-recall curve", "Precision").replace(
        "precision-recall curve", "precision")
    (tmp_path / "a.qmd").write_text(d + "\n" + EXM_TABLE, encoding="utf-8")
    git("add", "a.qmd")
    git("commit", "-q", "-m", "c")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEOM_WHOLE_TREE", "true")
    monkeypatch.setenv("GEOM_FAIL", "true")
    assert geo.main() == 0
    capsys.readouterr()
    monkeypatch.setenv("GEOM_DEFINITIONS", "all")
    assert geo.main() == 1
    assert "Definition def-pr-curve" in capsys.readouterr().out
    monkeypatch.setenv("GEOM_DEFINITIONS", "bogus")
    assert geo.main() == 0
    assert "is not 'geometric', 'new' or 'all'" in capsys.readouterr().out


def test_new_mode_checks_a_plain_definition_only_when_the_diff_adds_it():
    """gha#2262: an old definition can be edited before its figure is drawn."""
    plain = DEF.replace("Precision-recall curve", "Precision").replace(
        "precision-recall curve", "precision")
    corpus = {"a.qmd": (plain + "\n" + EXM_TABLE).split("\n")}
    opener = corpus["a.qmd"].index("::: {#def-pr-curve}") + 1

    def found(keep, **kw):
        return len(geo.check_definitions(corpus, {"a.qmd": keep}, **kw)[0])

    assert found({opener}, new_definitions=True) == 1
    assert found({opener + 4}, new_definitions=True) == 0
    assert found({opener + 4}, all_definitions=True) == 1
    assert found({opener}) == 0


def test_new_mode_still_checks_a_touched_geometric_definition():
    corpus = {"a.qmd": (DEF + "\n" + EXM_TABLE).split("\n")}
    opener = corpus["a.qmd"].index("::: {#def-pr-curve}") + 1
    wanted = {"a.qmd": {opener + 4}}
    assert len(geo.check_definitions(corpus, wanted, new_definitions=True)[0]) == 1


def test_new_mode_through_main_on_a_pull_request(tmp_path, monkeypatch, capsys):
    import subprocess

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t",
                        "-c", "user.email=t@example.com", *args],  # phi-allow: synthetic test address
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    plain = DEF.replace("Precision-recall curve", "Precision").replace(
        "precision-recall curve", "precision")
    page = tmp_path / "a.qmd"
    git("init", "-q", "-b", "main")
    page.write_text(plain + "\n" + EXM_TABLE, encoding="utf-8")
    git("add", "a.qmd")
    git("commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEOM_BASE_REF", "HEAD")
    monkeypatch.setenv("GEOM_DEFINITIONS", "new")
    edited = plain.replace("precision", "exactness", 1)
    assert edited != plain
    page.write_text(edited + "\n" + EXM_TABLE, encoding="utf-8")
    assert geo.main() == 0
    capsys.readouterr()
    added = plain.replace("def-pr-curve", "def-added")
    page.write_text(plain + "\n" + EXM_TABLE + "\n" + added + "\n" + EXM_TABLE,
                    encoding="utf-8")
    assert geo.main() == 1
    out = capsys.readouterr().out
    assert "Definition def-added" in out and "def-pr-curve is" not in out


def test_definitions_default_agrees_across_action_and_workflow():
    action = (_DIR / "action.yml").read_text(encoding="utf-8")
    workflow = (_DIR.parent / ".github" / "workflows"
                / "check-geometric-figures.yml").read_text(encoding="utf-8")
    assert "default: 'geometric'" in action.split("  definitions:")[1].split("  fail:")[0]
    assert "default: 'geometric'" in workflow.split("      definitions:")[1].split("      fail:")[0]
    assert "GEOM_DEFINITIONS: ${{ inputs.definitions }}" in action


def test_link_target_in_bold_term_does_not_count():
    d = ("::: {#def-dm}\n\n#### Design matrix\n\n"
         "The **[design matrix](https://x.org/projections.html#d)** is X.\n\n:::\n")
    assert def_findings({"a.qmd": d + "\n" + EXM_TABLE}) == []


def test_subfiles_through_parent_includes():
    parent = ("{{< include _s/_def-pr-curve.qmd >}}\n\n{{< slidebreak >}}\n\n"
              "{{< include _s/_exm-pr-curve.qmd >}}\n")
    files = {"ch/p.qmd": parent, "ch/_s/_def-pr-curve.qmd": DEF,
             "ch/_s/_exm-pr-curve.qmd": EXM_TABLE}
    found = def_findings(files)
    assert [(f[0], f[1]) for f in found] == [("ch/_s/_def-pr-curve.qmd", 1)]
    files["ch/_s/_exm-pr-curve.qmd"] = EXM_FIG
    assert def_findings(files) == []


def test_fig_subfile_include_in_example_counts():
    exm = EXM_TABLE.replace("A table.", "{{< include _fig-pr.qmd >}}")
    assert def_findings({"a.qmd": DEF + "\n" + exm}) == []


def test_another_result_before_any_example_stops_the_search():
    thm = "::: {#thm-x}\n\n#### T\n\nA result.\n\n:::\n"
    assert def_findings({"a.qmd": DEF + "\n" + thm + "\n" + EXM_TABLE}) == []


def test_diff_scope_reports_when_definition_or_example_is_touched():
    parent = ("{{< include _s/_def-pr-curve.qmd >}}\n\n"
              "{{< include _s/_exm-pr-curve.qmd >}}\n")
    files = {"p.qmd": parent, "_s/_def-pr-curve.qmd": DEF,
             "_s/_exm-pr-curve.qmd": EXM_TABLE}
    assert def_findings(files, {"other.qmd": {1}}) == []
    assert len(def_findings(files, {"_s/_exm-pr-curve.qmd": {5}})) == 1
    assert len(def_findings(files, {"_s/_def-pr-curve.qmd": {5}})) == 1
    assert def_findings(files, {"_s/_def-pr-curve.qmd": {99}}) == []


FIG = "![Ellipses](a.svg)\n"


def unpaired(tmp_path, monkeypatch, files, window=40):
    monkeypatch.chdir(tmp_path)
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    corpus = {rel: text.split("\n") for rel, text in files.items()}
    claims = [(rel, n) for rel, lines in corpus.items() for n in geo.check_lines(lines, None, window)[0]]
    return sorted(geo.Site(corpus).still_missing(claims, window))


def test_a_subfile_claim_sees_the_figure_of_its_page(tmp_path, monkeypatch):
    files = {"p.qmd": "{{< include _s/_a.qmd >}}\n\n" + FIG, "_s/_a.qmd": CLAIM}
    assert unpaired(tmp_path, monkeypatch, files) == []


def test_a_subfile_claim_with_no_figure_anywhere_is_flagged(tmp_path, monkeypatch):
    files = {"p.qmd": "{{< include _s/_a.qmd >}}\n\nText.\n", "_s/_a.qmd": CLAIM}
    assert unpaired(tmp_path, monkeypatch, files) == [("_s/_a.qmd", 1)]


def test_a_figure_beyond_the_window_does_not_count(tmp_path, monkeypatch):
    files = {"p.qmd": "{{< include _s/_a.qmd >}}\n" + "\nText.\n" * 4 + FIG, "_s/_a.qmd": CLAIM}
    assert unpaired(tmp_path, monkeypatch, files, window=3) == [("_s/_a.qmd", 1)]


def test_a_figure_in_a_sibling_or_nested_subfile_counts(tmp_path, monkeypatch):
    files = {"p.qmd": "{{< include _s/_a.qmd >}}\n\n{{< include _s/_b.qmd >}}\n",
             "_s/_a.qmd": "{{< include _s/_c.qmd >}}\n", "_s/_c.qmd": CLAIM, "_s/_b.qmd": FIG}
    assert unpaired(tmp_path, monkeypatch, files) == []


@pytest.mark.parametrize("sibling", [
    "<!-- no-figure: another claim -->\n", "<!-- todo\n", "```r\nx\n", CLAIM.strip(),
])
def test_a_sibling_file_cannot_silence_a_claim(tmp_path, monkeypatch, sibling):
    files = {"p.qmd": "{{< include _x.qmd >}}\n{{< include _a.qmd >}}\n", "_x.qmd": sibling, "_a.qmd": CLAIM}
    assert ("_a.qmd", 1) in unpaired(tmp_path, monkeypatch, files)


def test_a_quoted_include_is_followed(tmp_path, monkeypatch):
    files = {"p.qmd": '{{< include "_a.qmd" >}}\n\n' + FIG, "_a.qmd": CLAIM}
    assert unpaired(tmp_path, monkeypatch, files) == []


def test_one_including_page_with_a_figure_is_enough(tmp_path, monkeypatch):
    include = "{{< include _s/_a.qmd >}}\n\n"
    files = {"p.qmd": include + "Text.\n", "q.qmd": include + FIG, "_s/_a.qmd": CLAIM}
    assert unpaired(tmp_path, monkeypatch, files) == []


def test_an_include_cycle_ends(tmp_path, monkeypatch):
    files = {"_a.qmd": CLAIM + "{{< include _b.qmd >}}\n", "_b.qmd": "{{< include _a.qmd >}}\n"}
    assert unpaired(tmp_path, monkeypatch, files) == [("_a.qmd", 1)]


def test_run_check_drops_a_claim_paired_in_its_page(tmp_path, monkeypatch):
    unpaired(tmp_path, monkeypatch, {
        "p.qmd": "{{< include _s/_a.qmd >}}\n\n{{< include _s/_f.md >}}\n", "_s/_f.md": FIG,
        "_s/_a.qmd": CLAIM, "_s/_b.qmd": CLAIM})
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    report = geo.run_check("", ["*.qmd"], [], True, 40)
    assert [f[:2] for f in report.findings] == [("_s/_b.qmd", 1)]
