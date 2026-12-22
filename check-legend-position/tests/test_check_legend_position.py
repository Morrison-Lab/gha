"""Unit tests for check-legend-position.

Covers the flagged places in each library, the places that pass, the legends
left to a default place, the code read, the allow comment, the scope, main()'s
exit codes under the CLP_ prefix, and the defaults the action, the reusable
workflow, and the script must agree on. The diff model is the shared engine in
check-write-idiom, which has its own tests.

The script's name has a hyphen, so load it by path.
"""

import importlib.util
import re
import subprocess
import time
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_legend_position", _DIR / "check-legend-position.py"
)
assert _spec is not None and _spec.loader is not None
clp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(clp)

RIGHT = 'p + theme(legend.position = "right")'


def page(code: str, engine: str = "r") -> str:
    return f"```{{{engine}}}\n{code}\n```\n"


def flagged(text: str, implicit: bool = False, path: str = "page.qmd"):
    return [f.line for f in clp.find_all(text.split("\n"), path, implicit)]


@pytest.mark.parametrize("engine,code", [
    ("r", RIGHT),
    ("r", "p + theme(legend.position='left')"),
    ("r", 'p + theme(legend.position = "top")'),
    ("python", 'fig.legend(loc="outside right center")'),
    ("python", 'fig.legend(loc="outside upper center", ncols=2)'),
    ("python", 'ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1))'),
    ("r", 'layout(p, legend = list(orientation = "v"))'),
    ("r", "layout(p, legend = list(x = 1.05, y = 0.5))"),
    ("python", 'fig.update_layout(legend=dict(orientation="v"))'),
    ("python", "fig.update_layout(legend={'x': 1.1})"),
    ("python", "fig.update_layout(legend_x=1.1)"),
    ("python", 'fig.update_layout(legend_orientation="v")'),
    ("ojs", "Plot.plot({color: {legend: true}})"),
    ("ojs", "Plot.plot({color: {legend: 'swatches'}})"),
    ("r", "p + guides(color = guide_legend(nrow = 2, position = 'right'))"),
    ("python", "p + theme(legend_position='right')"),
    ("r", "guides(color = guide_legend(override.aes = list(size = 3), position = 'right'))"),
    ("python", "ax.legend(loc='upper right', bbox_to_anchor=(1.35, 1))"),
    ("python", "y = a // 2; ax.legend(bbox_to_anchor=(1.02, 1))"),
    ("r", "labs(title = 'Case # 3') + theme(legend.position = 'right')"),
    ("r", "layout(p, legend = list(x = 2))"),
    ("python", "ax.legend(bbox_to_anchor=[1.05, 1])"),
    ("python", 'ax.legend(loc="center left", bbox_to_anchor=(1, 0.5))'),
])
def test_a_legend_beside_or_above_is_flagged(engine, code):
    assert flagged(page(code, engine)) == [2]


@pytest.mark.parametrize("engine,code", [
    ("r", 'p + theme(legend.position = "bottom")'),
    ("r", 'p + theme(legend.position = "none")'),
    ("r", 'p + theme(legend.position = "inside", legend.position.inside = c(0.9, 0.1))'),
    ("python", 'fig.legend(loc="outside lower center")'),
    ("python", 'ax.legend(loc="upper left")'),
    ("python", "ax.legend(bbox_to_anchor=(0.5, -0.15))"),
    ("r", 'layout(p, legend = list(orientation = "h", x = 0.5, y = -0.2))'),
    ("r", "layout(p, legend = list(title = list(text = 'Group')), xaxis = list(x = 1.5))"),
    ("python", 'fig.add_bar(orientation="v")'),
    ("ojs", 'plot.legend("color")'),
    ("ojs", "Plot.plot({color: {legend: false}})"),
    ("python", 'fig.update_layout(legend=dict(orientation="h", y=-0.3, xanchor="right", x=1.02))'),
    ("python", 'fig.update_layout(legend_font_size=10); fig.add_bar(orientation="v")'),
    ("python", "fig.update_layout(legend_title_text='g', coloraxis_colorbar=dict(x=1.02))"),
    ("python", 'ax.legend(loc="lower right", bbox_to_anchor=(1, 0))'),
    ("python", 'ax.legend(loc="upper left", bbox_to_anchor=(1, -0.2))'),
    ("python", "inset_axes(ax, 1, 1, bbox_to_anchor=(1, 0, 1, 1))"),
    ("r", "# " + RIGHT),
    ("r", "x = 1 #" + RIGHT),
    ("r", "guides(fill = guide_colorbar(title.position = 'top', label.position = 'left'))"),
    ("r", "scale_y_continuous(guide = guide_axis(position = 'right'))"),
    ("python", "fig.update_layout(legend_orientation='h', legend_x=1.05)"),
    ("ojs", "// color: {legend: true}"),
    ("r", "ggplot(d, aes(x, y, color = g)) + geom_point()"),
])
def test_these_places_pass(engine, code):
    assert flagged(page(code, engine)) == []


def test_a_color_string_does_not_hide_the_rest_of_its_line():
    assert flagged(page(f'scale(values = "#0072B2") + {RIGHT}')) == [2]


@pytest.mark.parametrize("engine,code", [
    ("r", "ggplot(d, aes(x, y, color = g)) + geom_point()"),
    ("r", "ggplot(d) +\n  geom_col(aes(factor(x), y, fill = g))"),
    ("r", "layout(p, showlegend = TRUE)"),
    ("python", "fig.update_layout(showlegend=True)"),
    ("r", "ggplot(d, aes(x = log(as.numeric(y)), color = g)) + geom_point()"),
])
def test_a_legend_with_no_place_is_flagged_with_implicit(engine, code):
    assert flagged(page(code, engine), implicit=True) == [2]


@pytest.mark.parametrize("engine,code", [
    ("r", "ggplot(d, aes(x, y)) + geom_point(color = 'red')"),
    ("r", 'ggplot(d, aes(x, y, color = g)) + theme(legend.position = "bottom")'),
    ("r", "ggplot(d, aes(x, y, color = g)) + geom_point(show.legend = FALSE)"),
    ("r", 'ggplot(d, aes(x, y, color = g)) + guides(color = "none")'),
    ("r", "ggplot(d, aes(x, y, color = g)) + guides(color = guide_none())"),
    ("r", "ggplot(d, aes(x, y, color = g)) + scale_color_identity()"),
    ("python", "ggplot(d, aes('x', 'y', color='g')) + theme(legend_position='bottom')"),
    ("r", 'layout(p, showlegend = TRUE, legend = list(orientation = "h"))'),
    ("python", "fig.update_layout(showlegend=False)"),
])
def test_implicit_passes_a_placed_or_absent_legend(engine, code):
    assert flagged(page(code, engine), implicit=True) == []


def test_long_lines_are_read_in_linear_time():
    start = time.monotonic()
    for code in ('loc="outside' + " " * 20000 + "!", "legend=list(" * 4000,
                 "legend_a " * 4000, "aes(" * 4000, "guide_legend(" * 4000):
        assert flagged(page(code, "python"), implicit=True) == []
    assert time.monotonic() - start < 10


def test_a_script_is_read_in_full_and_a_plain_fence_is_not():
    assert flagged("x <- 1\n" + RIGHT, path="plot.R") == [2]
    assert flagged("#' ```r\n#' x\n#' ```\n" + RIGHT, path="plot.R") == [4]
    assert flagged("<!--\n" + page(RIGHT) + "-->\n") == []
    assert flagged("Avoid legend.position = 'right' in ggplot2.") == []
    assert flagged(f"```r\n{RIGHT}\n```\n") == []
    assert flagged("Write `legend.position = \"right\"`.\n\n" + page("x")) == []


def test_the_allow_comment_needs_a_reason():
    comment = "# check-legend-position: allow: drawn for print only"
    assert flagged(page(f"{RIGHT}  {comment}")) == []
    assert flagged(page(f"{comment}\n{RIGHT}")) == []
    assert flagged(page(f"{RIGHT}  # check-legend-position: allow:")) == [2]
    ojs = "Plot.plot({color: {legend: true}}) /* check-legend-position: allow: */"
    assert flagged(page(ojs, "ojs")) == [2]


def test_scope_is_the_line_or_the_chunk_for_an_implicit_legend(monkeypatch):
    lines = page(f"ggplot(d, aes(x, y, color = g))\n{RIGHT}").split("\n")
    assert [n for n in range(1, 6) if clp.scan_file(lines, {n}, "page.qmd")[0]] == [3]
    lines = page("p + theme(legend.position =\n  'right')").split("\n")
    assert [n for n in range(1, 6) if clp.scan_file(lines, {n}, "page.qmd")[0]] == [2, 3]
    lines = page("ggplot(d, aes(x, y, color = g)) +\n  geom_point()").split("\n")
    monkeypatch.setenv("CLP_IMPLICIT", "true")
    assert [n for n in range(1, 6) if clp.scan_file(lines, {n}, "page.qmd")[0]] == [2, 3]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "page.qmd").write_text(page("x <- 1"))
    (tmp_path / "old.R").write_text(RIGHT + "\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    for key in ("GLOBS", "PATHS_IGNORE", "FAIL", "WHOLE_TREE", "IMPLICIT"):
        monkeypatch.delenv("CLP_" + key, raising=False)
    monkeypatch.setenv("CLP_BASE_REF", "HEAD")
    return tmp_path


def test_an_added_legend_fails(repo, monkeypatch, capsys):
    (repo / "page.qmd").write_text(page(f"x <- 1\n{RIGHT}"))
    assert clp.main() == 1
    out = capsys.readouterr().out
    assert "::error file=page.qmd,line=3::This code places a ggplot2 legend at the right." in out
    assert "old.R" not in out
    monkeypatch.setenv("CLP_FAIL", "false")
    assert clp.main() == 0
    assert "::warning file=page.qmd,line=3::" in capsys.readouterr().out


def test_no_base_skips_under_its_own_name(repo, monkeypatch, capsys):
    monkeypatch.setenv("CLP_BASE_REF", "")
    assert clp.main() == 0
    assert capsys.readouterr().out.startswith("Skipping the legend-position check")


def test_whole_tree_reads_the_default_globs(repo, monkeypatch, capsys):
    monkeypatch.setenv("CLP_WHOLE_TREE", "true")
    assert clp.main() == 1
    assert "file=old.R,line=1" in capsys.readouterr().out


def test_defaults_agree_across_action_workflow_and_script():
    workflows = _DIR.parent / ".github/workflows"
    if (workflows / ".restored-from-default-branch").is_file():
        # The review job restores the default branch's workflows (gha#765),
        # which may not hold this one yet.
        pytest.skip("workflows restored from the default branch")
    action = (_DIR / "action.yml").read_text()
    workflow = (workflows / "check-legend-position.yml").read_text()
    for text in (action, workflow):
        assert f"default: '{clp.DEFAULT_GLOBS}'" in text
    assert clp._DEFAULT_FAIL is True and clp._DEFAULT_IMPLICIT is False
    assert re.search(r"  fail:\n(?:.*\n)*?\s+default: 'true'", action)
    assert re.search(r"  fail:\n(?:.*\n)*?\s+default: true", workflow)
    assert re.search(r"  implicit:\n(?:.*\n)*?\s+default: 'false'", action)
    assert re.search(r"  implicit:\n(?:.*\n)*?\s+default: false", workflow)
    for var in ("BASE_REF", "WHOLE_TREE", "GLOBS", "PATHS_IGNORE", "FAIL", "IMPLICIT"):
        assert f"CLP_{var}:" in action
