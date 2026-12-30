"""Unit tests for check-contour-3d.

Covers what counts as a contour call and a 3D plot, the three ways a file is
satisfied (a 3D call, a 3D include or sibling, the exemption comment and its
reason), code fences and comments, diff scoping, and the defaults the action,
the reusable workflow and the script must agree on.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_contour_3d", _DIR / "check-contour-3d.py"
)
assert _spec is not None and _spec.loader is not None
c3d = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c3d)


def chunk(body: str) -> str:
    return "```{r}\n" + body + "\n```\n"


def flagged(text: str, rel=None):
    """First contour-call lines of the figures with no 3D plot."""
    found, _ = c3d.scan_file(text.split("\n"), None, rel)
    return [f.first_call for f in found]


@pytest.mark.parametrize("call", [
    "ggplot(d, aes(x, y, z = z)) + geom_contour()",
    "ggplot(d) + geom_contour_filled()",
    "stat_contour(aes(z = z))",
    "plotly::add_contour(p, z = z)",
    "contour(x, y, z)",
    "filled.contour(x, y, z)",
    "ax.contour(X, Y, Z)",
    "plt.contourf(X, Y, Z)",
    "Plot.contour(data)",
    'plot_ly(z = z, type = "contour")',
    "fig.add_trace(go.Contour(x=x, y=y, z=z))",
    'Plotly.newPlot(div, [{type: "contour", z}])',
    'Plotly.newPlot(div, [{"type": "contour", "z": z}])',
])
def test_contour_calls_are_flagged(call):
    assert flagged(chunk(call)) == [2]


def test_plotly_contours_argument_is_not_a_contour_plot():
    assert flagged(chunk("add_surface(z = z, contours = list(z = zc))")) == []


def test_contour_in_prose_is_not_flagged():
    assert flagged("A contour plot of the loss.\n") == []


def test_contour_in_html_comment_is_not_flagged():
    assert flagged("<!--\n" + chunk("contour(x, y, z)") + "-->\n") == []


@pytest.mark.parametrize("call", [
    "add_surface(x = x, y = y, z = z)",
    "ax.plot_surface(X, Y, Z)",
    "ax.plot_trisurf(x, y, z)",
    "persp(x, y, z)",
    "persp3d(x, y, z)",
    'plot_ly(z = z, type = "surface")',
    "fig.add_trace(go.Surface(x=x, y=y, z=z))",
    'Plotly.react(div, [{type: "surface", x, y, z}])',
    'Plotly.react(div, [{"type": "surface", "z": z}])',
])
def test_a_3d_call_in_the_file_satisfies_it(call):
    doc = chunk("contour(x, y, z)") + "\n" + chunk(call)
    assert flagged(doc) == []


@pytest.mark.parametrize("line", [
    "{{< include pds/_subfiles/_fig-a-3d.qmd >}}",
    "{{< include _subfiles/_fig_a_3d.qmd >}}",
])
def test_a_3d_include_satisfies_it(line):
    assert flagged(chunk("contour(x, y, z)") + "\n" + line + "\n") == []


def test_exemption_with_a_reason_satisfies_it():
    doc = "<!-- no-3d: a density estimated from data -->\n" + chunk("contour(x, y, z)")
    assert flagged(doc) == []


def test_exemption_without_a_reason_does_not():
    doc = "<!-- no-3d: -->\n" + chunk("contour(x, y, z)")
    assert flagged(doc) == [3]


def test_sibling_3d_subfile_satisfies_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "_fig-a.qmd").write_text("x")
    assert flagged(chunk("contour(x, y, z)"), "_fig-a.qmd") == [2]
    (tmp_path / "_fig-a-3d.qmd").write_text("x")
    assert flagged(chunk("contour(x, y, z)"), "_fig-a.qmd") == []


def test_scope_keeps_only_figures_with_an_added_line():
    doc = chunk("contour(x, y, z)") + "\n" + chunk("contour(a, b, c)")
    found, seen = c3d.scan_file(doc.split("\n"), {7}, None)
    assert seen == 2
    assert [f.first_call for f in found] == [6]
    found, _ = c3d.scan_file(doc.split("\n"), set(), None)
    assert found == []


CONTOUR = chunk("contour(x, y, z)")
SURFACE = chunk("persp(x, y, z)")


@pytest.fixture(autouse=True)
def in_an_empty_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def separate(files, keep=None):
    """(file, line) of each contour figure whose 3D plot is in another figure."""
    for rel, text in files.items():
        Path(rel).parent.mkdir(parents=True, exist_ok=True)
        Path(rel).write_text(text)
    pages = {rel: c3d.scan_page(text.split("\n")) for rel, text in files.items()}
    corpus = c3d.Corpus(pages)
    return [(rel, f.first_call) for rel, text in files.items()
            for f in c3d.unpaired(text.split("\n"), keep, rel, corpus)]


def fig(name, body):
    return f"::: {{#fig-{name}}}\n{body}\nCaption.\n:::\n"


def test_two_figures_are_separate():
    assert separate({"a.qmd": fig("a", CONTOUR) + fig("b", SURFACE)}) == [("a.qmd", 3)]


def test_two_plots_with_no_figure_div_are_separate():
    assert separate({"a.qmd": CONTOUR + SURFACE}) == [("a.qmd", 2)]


@pytest.mark.parametrize("body", [
    CONTOUR + SURFACE,
    "::: {#fig-l}\n" + CONTOUR + ":::\n::: {#fig-r}\n" + SURFACE + ":::\n",
    CONTOUR + "{{< include _x-3d.qmd >}}\n",
])
def test_one_figure_div_around_both_is_paired(body):
    assert separate({"a.qmd": fig("a", body)}) == []


def test_one_chunk_that_draws_both_is_paired():
    assert separate({"a.qmd": chunk("contour(x, y, z)\npersp(x, y, z)")}) == []


def test_an_including_file_can_pair_two_subfiles():
    both = includes("sub/_flat.qmd", "sub/_surface.qmd")
    files = {"sub/_flat.qmd": CONTOUR, "sub/_surface.qmd": SURFACE}
    assert separate({"p.qmd": fig("p", both), **files}) == []
    assert separate({"p.qmd": both, **files}) == [("sub/_flat.qmd", 2)]


def includes(*paths):
    return "".join(f"{{{{< include {p} >}}}}\n" for p in paths)


def test_an_include_through_a_link_to_the_repository_pairs(tmp_path):
    (tmp_path / "site").symlink_to(".")
    files = {"_s/_c.qmd": CONTOUR, "_s/_top.qmd": SURFACE,
             "w.qmd": fig("a", includes("site/_s/_c.qmd", "/_s/_top.qmd"))}
    assert separate(files) == []


def test_a_nested_include_pairs_on_either_side():
    files = {"_s/_c.qmd": CONTOUR, "_s/_p.qmd": SURFACE, "_s/_panel.qmd": includes("_s/_c.qmd"),
             "_s/_surf.qmd": includes("_s/_p.qmd")}
    assert separate({"w.qmd": fig("a", includes("_s/_panel.qmd", "_s/_surf.qmd")), **files}) == []


def test_a_file_of_the_same_name_elsewhere_does_not_pair():
    files = {"a/w.qmd": fig("a", includes("_plot.qmd", "_other.qmd")), "a/_plot.qmd": "Text.\n",
             "a/_other.qmd": SURFACE, "b/_plot.qmd": CONTOUR}
    assert separate(files) == [("b/_plot.qmd", 2)]


def test_an_include_cycle_ends():
    files = {"a.qmd": CONTOUR + includes("b.qmd"), "b.qmd": includes("a.qmd")}
    assert separate(files) == [("a.qmd", 2)]


def test_a_wrapper_in_an_ignored_path_pairs(tmp_path):
    files = {"_s/_c.qmd": CONTOUR, "_s/_c-3d.qmd": SURFACE,
             "slides/w.md": fig("a", includes("_s/_c.qmd", "_s/_c-3d.qmd"))}
    separate(files)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    report = c3d.run_check("", ["*.qmd"], c3d.diffscope.compile_ignores(["slides/**"]), True)
    assert (report.figures, report.findings) == (1, [])


def test_run_check_accepts_a_pair_made_by_the_including_page(tmp_path):
    separate({"_c.qmd": CONTOUR, "_surf.qmd": SURFACE, "_d.qmd": CONTOUR,
              "w.qmd": fig("a", includes("_c.qmd", "_surf.qmd"))})
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    report = c3d.run_check("", ["*.qmd"], [], True)
    assert [f[:2] for f in report.findings] == [("_d.qmd", 2)]


def shown_in(condition, body):
    return f"::: {{{condition}}}\n{body}\n:::\n"


HTML = '.content-visible when-format="html"'
NOT_HTML = '.content-visible unless-format="html"'
PDF = '.content-visible when-format="pdf"'


def is_split(files, paired=True):
    """Whether the contour in ``page.qmd`` is shown without its 3D plot somewhere."""
    corpus = c3d.Corpus({rel: c3d.scan_page(text.split("\n")) for rel, text in files.items()})
    return bool(c3d.split(files["page.qmd"].split("\n"), None, "page.qmd", corpus, paired))


@pytest.mark.parametrize("contour, surface, found", [
    (CONTOUR, SURFACE, False),
    (shown_in(PDF, CONTOUR), shown_in(HTML, SURFACE), True),
    (shown_in(PDF, CONTOUR), SURFACE, False),
    (CONTOUR, shown_in(HTML, SURFACE), True),
    (shown_in(HTML, CONTOUR), shown_in(HTML, SURFACE), False),
    (shown_in(HTML, CONTOUR), shown_in('.content-hidden when-format="pdf"', SURFACE), False),
    (shown_in(PDF, CONTOUR), shown_in('.content-hidden when-format="pdf"', SURFACE), True),
    (shown_in(PDF, CONTOUR), shown_in('.content-hidden unless-format="pdf"', SURFACE), False),
    (CONTOUR, shown_in(HTML, SURFACE) + "\n" + shown_in(NOT_HTML, SURFACE), False),
    (shown_in('.content-visible when-format="revealjs"', CONTOUR), shown_in(HTML, SURFACE), False),
    (CONTOUR, shown_in(".hidden", SURFACE), True),
    (shown_in(".hidden", CONTOUR), SURFACE, False),
    (CONTOUR, shown_in('.content-visible when-profile="solutions"', SURFACE), False),
    (CONTOUR, shown_in('.content-hidden when-meta="draft"', SURFACE), False),
    (CONTOUR, shown_in('.panel title=".hidden"', SURFACE), False),
])
def test_the_3d_plot_must_be_shown_wherever_the_contour_is(contour, surface, found):
    page = fig("a", contour + "\n" + surface)
    assert is_split({"page.qmd": page}) is found
    # The same two plots with no figure div, where the pairing rule is off.
    assert is_split({"page.qmd": contour + "\n" + surface}, paired=False) is found


def test_a_condition_around_the_whole_figure_hides_both():
    assert not is_split({"page.qmd": shown_in(PDF, fig("a", CONTOUR + "\n" + SURFACE))})


@pytest.mark.parametrize("contour, surface, found", [
    (PDF, HTML, True), (PDF, PDF, False), (HTML, ".panel", False), (".panel", HTML, True)])
def test_a_condition_around_an_include_counts(contour, surface, found):
    files = {"page.qmd": CONTOUR, "_s.qmd": SURFACE,
             "chapter.qmd": fig("a", shown_in(contour, includes("page.qmd")) + "\n"
                                + shown_in(surface, includes("_s.qmd")))}
    assert is_split(files) is found


def test_the_exemption_covers_formats():
    page = fig("a", CONTOUR + "\n" + shown_in(HTML, SURFACE))
    assert not is_split({"page.qmd": "<!-- no-3d: shown on the site only -->\n" + page})


@pytest.mark.parametrize("paired", [True, False])
def test_run_check_reports_a_split_once(tmp_path, paired):
    separate({"page.qmd": fig("a", shown_in(PDF, CONTOUR) + shown_in(HTML, SURFACE))})
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    report = c3d.run_check("", ["*.qmd"], [], True, paired)
    assert [(rel, line) for rel, line, _ in report.findings] == [("page.qmd", 4)]
    assert "Some output format shows" in report.findings[0][2]


def test_a_div_that_is_not_a_figure_does_not_pair():
    body = "::: {#exm-a}\n" + CONTOUR + SURFACE + ":::\n"
    assert separate({"a.qmd": body}) == [("a.qmd", 3)]


def test_the_exemption_and_the_scope_apply_to_pairing():
    text = CONTOUR + SURFACE
    assert separate({"a.qmd": "<!-- no-3d: density -->\n" + text}) == []
    assert separate({"a.qmd": text}, keep={5}) == []


@pytest.mark.parametrize("paired,code", [("true", 1), ("false", 0)])
def test_main_reads_require_paired(tmp_path, monkeypatch, paired, code):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "a.qmd").write_text(CONTOUR + SURFACE)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("C3D_WHOLE_TREE", "true")
    monkeypatch.setenv("C3D_FAIL", "true")
    monkeypatch.setenv("C3D_REQUIRE_PAIRED", paired)
    assert c3d.main() == code


def test_defaults_agree():
    action = (_DIR / "action.yml").read_text()
    workflow = (_DIR.parent / ".github" / "workflows" / "check-contour-3d.yml").read_text()
    assert c3d._DEFAULT_FAIL is False
    assert "default: 'false'" in action.split("fail:")[1]
    assert "default: false" in workflow.split("fail:")[1]
    assert "default: 'true'" in action.split("  require-paired:")[1]
    assert "default: true" in workflow.split("  require-paired:")[1]
    assert "C3D_REQUIRE_PAIRED: ${{ inputs.require-paired }}" in action
    assert "require-paired: ${{ inputs.require-paired }}" in workflow
    assert c3d._DEFAULT_ASPECT_FAIL is True
    assert "default: 'true'" in action.split("aspect-fail:")[1].split("runs:")[0]
    assert "default: true" in workflow.split("aspect-fail:")[1].split("jobs:")[0]


def scenes(text: str, keep=None):
    return c3d.scan_scenes(text.split("\n"), keep)


@pytest.mark.parametrize("engine, call", [
    ("r", "plot_ly() |> add_surface(z = z) |> layout(scene = list(xaxis = ax))"),
    ("r", 'plot_ly(x = x, y = y, z = z, type = "scatter3d")'),
    ("r", 'add_trace(p, type = "surface", z = z)'),
    ("python", "go.Figure(go.Surface(z=z))"),
    ("python", "fig.add_trace(go.Scatter3d(x=x, y=y, z=z))"),
    ("python", "px.scatter_3d(d, x='a', y='b', z='c')"),
    ("python", "fig.add_trace({'type': 'surface', 'z': z})"),
    ("python", "fig.add_trace(go.Cone(x=x, y=y, z=z))"),
    ("r", "add_mesh(p, x = x, y = y, z = z)"),
    ("r", "add_surface(p, z = z)  # TODO: set aspectmode"),
])
def test_a_scene_with_no_aspectmode_is_flagged(engine, call):
    assert scenes(f"```{{{engine}}}\n{call}\n```\n") == [2]


@pytest.mark.parametrize("text", [
    "```{r}\nadd_surface(p, z = z) |>\n  layout(scene = list(aspectmode = 'cube'))\n```\n",
    "```{python}\ngo.Surface(z=z)\nfig.update_scenes(aspectmode='data')\n```\n",
    "```{python}\ngo.Surface(z=z)\nfig.update_layout(scene_aspectmode='cube')\n```\n",
    "```{python}\ngo.Surface(z=z)\nfig.update_layout(scene2_aspectmode='cube')\n```\n",
    "```{r}\nadd_surface(p, z = z) |>\n  layout(scene = list(aspectratio = list(x = 1, y = 1, z = 1)))\n```\n",
    "```r\nadd_surface(p, z = z)\n```\n",
    "<!-- aspectmode-ok: scene_layout() sets it -->\n```{r}\nadd_surface(p, z = z)\n```\n",
    "<!--\n```{r}\nadd_surface(p, z = z)\n```\n-->\n",
    "```{r}\n# add_surface(p, z = z)\n```\n",
    "```{r}\nplot_ly(z = z, type = 'contour')\n```\n",
])
def test_these_chunks_need_no_aspectmode(text):
    assert scenes(text) == []


def test_a_commented_aspectmode_and_an_empty_reason_do_not_count():
    body = "```{r}\n# aspectmode = 'cube'\nadd_surface(p, z = z)\n```\n"
    assert scenes(body) == [3]
    assert scenes("<!-- aspectmode-ok: -->\n" + body) == [4]


def test_only_a_chunk_with_an_added_line_is_judged():
    doc = chunk("add_surface(p, z = z)") + "\n" + chunk("add_surface(q, z = z)")
    assert scenes(doc, {6}) == [6]
    assert scenes(doc, {4}) == []


@pytest.mark.parametrize("fail, code", [("true", 1), ("false", 0)])
def test_main_exit_code_follows_aspect_fail(tmp_path, monkeypatch, capsys, fail, code):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.qmd").write_text(chunk("add_surface(p, z = z)"))
    subprocess.run(["git", "init", "-q"], check=True)
    subprocess.run(["git", "add", "a.qmd"], check=True)
    monkeypatch.setenv("C3D_WHOLE_TREE", "true")
    monkeypatch.setenv("C3D_ASPECT_FAIL", fail)
    assert c3d.main() == code
    assert "file=a.qmd,line=2" in capsys.readouterr().out
