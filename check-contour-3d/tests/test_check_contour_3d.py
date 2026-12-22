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


def separate(files, keep=None):
    """(file, line) of each contour figure whose 3D plot is in another figure."""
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
    includes = "{{< include sub/_flat.qmd >}}\n{{< include sub/_surface.qmd >}}\n"
    files = {"sub/_flat.qmd": CONTOUR, "sub/_surface.qmd": SURFACE}
    assert separate({"p.qmd": fig("p", includes), **files}) == []
    assert separate({"p.qmd": includes, **files}) == [("sub/_flat.qmd", 2)]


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
