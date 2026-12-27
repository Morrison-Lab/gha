"""Unit tests for the unlabeled-axis rule of check-axis-titles (gha#2337).

Covers which chunks draw a figure, the ways to label or hide an axis, the
chunks left alone, the exemption, and which line a finding sits on.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_axis_titles_missing", _DIR / "check-axis-titles.py"
)
assert _spec is not None and _spec.loader is not None
axt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(axt)

OPEN = "fig, ax = plt.subplots()\n"
DRAW = OPEN + "ax.plot(x, y)\n"
X = '\nax.set_xlabel("Weight")'
Y = '\nax.set_ylabel("Horsepower")'
Z = '\nax.set_zlabel("Fuel")'
NOTE = "axis-title-ok: the panel titles name the values"


def page(code: str, opener: str = "```{python}") -> list:
    return f"Text.\n\n{opener}\n{code}\n```\n".split("\n")


def missing(code: str, opener: str = "```{python}", keep=None):
    return [(t.line, t.missing) for t in axt.scan_missing(page(code, opener), keep)[0]]


def axes(code: str) -> str:
    return "".join(found for _, found in missing(code))


def examined(code: str, keep=None) -> int:
    return axt.scan_missing(page(code), keep)[1]


# -- what is flagged ----------------------------------------------------------

def test_a_figure_with_no_labels_is_reported_on_its_first_drawing_call():
    assert missing(DRAW + "ax.scatter(x, y)") == [(5, "xy")]


def test_only_the_axes_left_out_are_named():
    assert axes(DRAW + X) == "y"
    assert axes(DRAW + Y) == "x"
    assert axes(DRAW + X + Y) == ""


def test_a_3d_figure_needs_a_z_label():
    code = 'ax = plt.figure().add_subplot(projection="3d")\nax.plot_surface(a, b, c)' + X + Y
    assert axes(code) == "z"
    assert axes(code + Z) == ""
    assert axes(DRAW + 'mode = "3d"' + X + Y) == ""


@pytest.mark.parametrize("code", [
    "plt.hist(x)",
    "plt.figure()\nplt.plot(x, y)",
    "plt.figure().add_subplot().plot(x, y)",
    "plt.gca().plot(x, y)",
    "fig = plt.figure()\nax = fig.add_subplot()\nax.plot(x, y)",
    "fig, axs = plt.subplots(2, 2)\naxs[0, 1].plot(x, y)",
    "fig, axs = plt.subplots(2, 2)\ncells = axs.ravel()\ncells[0].plot(x, y)",
    "fig, axs = plt.subplots(2, 2)\ncells = axs.flatten()\ncells[0].plot(x, y)",
    "fig, axd = plt.subplot_mosaic('AB')\naxd['A'].plot(x, y)",
    "fig, ax = plt.subplots()\nright = ax.twinx()\nright.plot(x, y)",
    "fig, axs = plt.subplots(2)\nfor ax in axs:\n    ax.plot(x, y)",
    "fig, axs = plt.subplots(2)\n[ax.plot(x, y) for ax in axs]",
    # The number paired with each panel is not a figure, so passing it on is fine.
    "fig, axs = plt.subplots(2)\nfor ax, d in zip(axs.flat, [1, 2]):\n    ax.plot(x, basis(d))",
    "fig, axs = plt.subplots(2)\nfor i, ax in enumerate(axs):\n    ax.plot(x, basis(i))",
    "fig, axs = plt.subplots(2)\nprint(len(axs))\naxs[0].plot(x, y)",
])
def test_each_way_to_open_and_draw_a_figure(code):
    assert axes(code) == "xy"


def test_the_lds_figure_with_titles_but_no_vertical_label():
    # lds, _linear-spline-basis_exm.qmd: panel titles stand in for the label.
    assert axes('f, axes = plt.subplots(2, 1)\naxes[0].plot(x, y);\n'
                'axes[0].set_title("f(x)");\naxes[1].set_xlabel("x");') == "y"


# -- ways to label, name, or hide an axis -------------------------------------

@pytest.mark.parametrize("line", [
    "plt.ylabel(name)",
    'fig.supylabel("Horsepower")',
    'plt.subplot(subplot_kw={"ylabel": "Horsepower"})',
    'ax.set(ylabel="Horsepower")',
    'ax.yaxis.set_label_text("Horsepower")',
    'plt.setp(ax, ylabel="Horsepower")',
    "ax.set_yticks([1, 2])",
    "ax.set_yticklabels(regions)",
    "ax.set(yticks=[])",
    'plt.yticks([0, 1], ["no", "yes"])',
    "ax.get_yaxis().set_visible(False)",
    "ax.tick_params(left=False, labelleft=False)",
    "ax.set_axis_off()",
    'ax.axis("off")',
    "ax.axis(False)",
    "ax.axis(visible=False)",
    "ax.scatter(x, regions)\nregions = ['US', 'Japan']",
])
def test_the_vertical_axis_passes(line):
    assert axes(DRAW + X + "\n" + line) == ""


@pytest.mark.parametrize("line", [
    'ax.axis("equal")',
    "ax.axis(xmin=0, xmax=10)",
    'ax.axis("equal", emit=False)',
    "ax.set(title=name)",
    'ax.set_title("the ylabel of a figure")',
    'ax.set_xticks([1, 2], ["US", "Japan"])',
    "ax.tick_params(labelbottom=False)",
    "ax.sharey(other)",
])
def test_the_vertical_axis_is_still_missing(line):
    assert axes(DRAW + X + "\n" + line) == "y"


@pytest.mark.parametrize("draw, left", [
    ('ax.bar(["US", "Japan"], y)', "y"),
    ('ax.plot("US", y)', "y"),
    ('ax.plot([f"{a} cars", f"{b} cars"], y)', "y"),
    ('regions = ["US", "Japan"]\nax.plot(regions, y)', "y"),
    ('ax.barh(["US", "Japan"], y)', "x"),
    ('ax.fill_betweenx(["US", "Japan"], a, b)', "x"),
    ('ax.scatter(x, ["US", "Japan"])', "x"),
    ('names, y = ["US", "Japan"], [1, 2]\nax.plot(names, y)', "y"),
    ('names = "US Japan".split()\nax.plot(names, y)', "y"),
    ('names = ["US", "Japan"]\nax.errorbar(x, names[::-1], xerr=se)', "x"),
    ('names = ["US", "Japan"]\nax.scatter(x, list(reversed(names)))', "x"),
    ('means = {"US": 3, "Japan": 4}\nax.plot(means.keys(), means.values())', "y"),
    ('means = {"US": 3, "Japan": 4}\nax.plot(list(means), y)', "y"),
    ('means = {"US": 3, "Japan": 4}\nfor k, v in means.items():\n    ax.scatter(k, v)', "y"),
    ('for g in ["US", "Japan"]:\n    ax.scatter([g] * 5, d[g])', "y"),
    ('for g, v in [("US", 3), ("Japan", 4)]:\n    ax.scatter(g, v)', "y"),
    # A name beside numbers in a loop names only its own column.
    ('for g, u, v in [("US", a, b), ("Japan", c, d)]:\n    ax.plot(u, v, label=g)', "xy"),
    ('for i, (g, v) in enumerate([("US", a), ("Japan", b)]):\n    ax.plot(x, v, label=g)', "xy"),
    ('groups = [("US", a), ("Japan", b)]\nfor g, v in groups:\n    ax.plot(x, v)', "xy"),
    # Strings that name a file, a type, or a column are not names on the axis.
    ('x, y = np.loadtxt("mpg.csv", unpack=True)\nax.plot(x, y)', "xy"),
    ('x = np.array([1, 2], dtype="float")\nax.plot(x, y)', "xy"),
    ('d = {"a": [1, 2], "b": [3, 4]}\nax.plot(d["a"], d["b"])', "xy"),
    ('d = {"a": [1, 2]}\nfor k in ["a"]:\n    ax.plot(d[k], y)', "xy"),
    ("ax.bar([1, 2], y, tick_label=regions)", "y"),
    ('ax.stackplot(x, a, b, labels=["US", "Japan"])', "xy"),
    ('ax.plot(y, "o")', "xy"),
    ('names = np.array(["US", "Japan"])\nax.errorbar(x, names, xerr=se)', "x"),
    ('names = [f"model {k}" for k in ks]\nax.plot(names, y)', "y"),
    ('ax.plot(d["weight"], d["mpg"])', "xy"),
    ("ax.plot(x[rows], y[rows])", "xy"),
    ('x = d["weight"].to_numpy()\nax.plot(x, y)', "xy"),
    ('ax.violinplot(groups, orientation="horizontal")', "xy"),
    ('ax.boxplot(groups, orientation="horizontal", tick_labels=regions)', ""),
    ("ax.boxplot(groups, tick_labels=regions)", "y"),
    ("ax.boxplot(groups, labels=regions)", "y"),
    ("ax.boxplot(groups, vert=False, tick_labels=regions)", ""),
    ("ax.boxplot(groups)", "xy"),
    # A bar chart's positions are names unless they are plainly numbers.
    ('ax.bar(d["region"], y)', "y"),
    ("ax.bar(list(counts), y)", "y"),
    ("ax.bar(*zip(*counts.items()))", "y"),
    ("ax.bar([1, 2], y)", "xy"),
    ("ax.bar(range(3), y)", "xy"),
    ("ax.bar(np.arange(3), y)", "xy"),
    ('ax.plot(x, y, label="US")', "xy"),
    ('ax.plot(x, y, "o")', "xy"),
])
def test_named_positions_label_their_axis(draw, left):
    assert axes(OPEN + draw) == left


# -- what is not judged -------------------------------------------------------

@pytest.mark.parametrize("code", [
    "ax.plot(x, y)",                                      # axes from an earlier chunk
    OPEN + "ax.axhline(0)",                               # a reference line alone
    OPEN + "ax.scatter(x=a, y=b)",                        # data given by name
    OPEN + "loss = optimizer.step(1)",                       # not a figure's method
    "canvas = bokeh.figure()\ncanvas.scatter(x, y)",      # not matplotlib's figure
    OPEN + "levels = ax.contour(a, b, c)\nplt.close()",   # drawn to compute
    "fig, ax = plt.subplots(\nax.plot(x, y)",             # not Python
    # Another library labels its own axes.
    "fig = plt.figure()\ndf.plot('a', 'b')\nplt.plot([0, 1], [0, 1])",
    "fig = plt.figure()\ndf.plot.scatter('a', 'b')\nplt.plot([0, 1], [0, 1])",
    "df.hist('a')\nplt.plot([0, 1], [0, 1])",
    "sns.heatmap(d)\nplt.plot([0, 1], [0, 1])",
    "sb.lmplot(d, x='a', y='b')\nplt.plot([0, 1], [0, 1])",
    "grid = sns.FacetGrid(d)\nplt.plot([0, 1], [0, 1])",
    "curve = df.plot()\nplt.plot([0, 1], [0, 1])",
    "curve = RocCurveDisplay.from_estimator(fit, x, y)\nplt.plot([0, 1], [0, 1])",
    "nx.draw(graph)\nplt.scatter(x, y)",
    # Text placed by hand can be the label.
    DRAW + 'fig.text(0.5, 0.02, "Weight")',
    DRAW + 'plt.figtext(0.5, 0.02, "Weight")',
    OPEN + 'ax.imshow(image)\nax.plot(x, y, "r.")',
    # Other code can set the label.
    DRAW + "sns.heatmap(d, ax=ax)",
    DRAW + "label_axes(ax)",
    DRAW + 'label_axes("Weight", "Horsepower")',
    DRAW + "limits = label_axes(ax)",
    DRAW + "limits = label_axes(target=ax)",
    DRAW + "limits = label_axes(plt.gca())",
    DRAW + "style.finish([ax], names)",
    DRAW + "setattr(ax, name, value)",
    DRAW + "ax.set(**labels)",
    DRAW + "plt.setp(ax, **labels)",
    DRAW + "done = list(map(label_axes, [ax]))",
    "fig, ax = plt.subplots(**options)\nax.plot(x, y)",
    # A polar plot or a map has no x and y axes.
    'fig, ax = plt.subplots(subplot_kw={"projection": "polar"})\nax.plot(x, y)',
    "ax = plt.subplot(polar=True)\nax.plot(x, y)",
    'fig, ax = plt.subplots(subplot_kw={"polar": True})\nax.plot(x, y)',
    "ax = plt.axes(projection=ccrs.PlateCarree())\nax.plot(x, y)",
])
def test_a_chunk_that_is_not_judged(code):
    assert missing(code) == []
    assert examined(code) == 0


@pytest.mark.parametrize("option", [
    "eval: false", "include: false", "eval: False", "eval : false", "output: false", "fig-show: hide",
])
def test_a_chunk_whose_figure_no_reader_sees(option):
    assert missing(f"#| {option}\n" + DRAW) == []
    assert axes("#| echo: false\n" + DRAW) == "xy"


def test_a_figure_drawn_in_a_function_is_not_judged():
    code = "def draw(x):\n    fig, ax = plt.subplots()\n    ax.plot(x, x)\n"
    assert examined(code) == 0
    assert examined(code + "draw(x)") == 0
    assert axes(code + "plt.plot(x, y)") == "xy"


def test_a_call_that_reads_the_figure_does_not_hide_it():
    assert axes(DRAW + "ax.plot(np.linspace(0, 1), y, **style)") == "xy"
    assert axes(DRAW + "plt.sca(ax)") == "xy"
    assert axes(DRAW + "panels = []\npanels.append(1)\nprint(panels)") == "xy"
    assert axes(DRAW + "colors = plt.cm.viridis\nshades = pick(colors)") == "xy"
    assert axes(DRAW + "fig.colorbar(points, ax=ax)") == "xy"
    assert axes(DRAW + "limits = ax.get_xlim()\nax.scatter(grid(limits), y)") == "xy"


def test_only_a_chunk_that_runs_is_read():
    assert missing(DRAW, "```python") == []
    assert missing(DRAW, "```{r}") == []
    shown = ["````markdown", *page(DRAW), "````"]
    assert axt.scan_missing(shown, None) == ([], 0)


# -- exemption and scope ------------------------------------------------------

def test_an_exemption_needs_a_reason_and_a_drawing_call():
    assert axes(OPEN + f"ax.plot(x, y)  # {NOTE}") == ""
    assert axes(OPEN + f"# {NOTE}\nax.plot(x, y)") == ""
    assert axes(OPEN + f"ax.plot(\n  x, y  # {NOTE}\n)") == ""
    assert axes(OPEN + "ax.plot(x, y)  # axis-title-ok:") == "xy"
    assert axes(DRAW + f"ax.legend()\nax.grid()  # {NOTE}") == "xy"


def test_another_titles_exemption_does_not_cover_the_figure():
    assert axes(OPEN + 'ax.set_xlabel("x")  # axis-title-ok: the algebra uses x\nax.plot(x, y)') == "y"


def test_an_exempt_figure_is_still_examined():
    assert examined(OPEN + f"ax.plot(x, y)  # {NOTE}") == 1


def test_a_figure_is_reported_on_the_drawing_line_the_diff_touches():
    code = OPEN + "ax.plot(\n  x, y\n)\nax.scatter(x, y)\nax.legend()"
    assert missing(code, keep={8}) == [(8, "xy")]
    assert missing(code, keep={6, 8}) == [(6, "xy")]
    assert missing(code, keep={4, 9}) == []
    assert examined(code, keep={4, 9}) == 0


def test_the_message_names_each_call_to_add():
    found, _ = axt.scan_missing(page(DRAW), None)
    message = axt.format_message(found[0])
    assert 'ax.set_xlabel("...") and ax.set_ylabel("...")' in message


def test_run_check_reads_pages_and_not_scripts(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.qmd").write_text("\n".join(page(DRAW)))
    # A script's docstring can show a chunk, which is not a figure.
    (tmp_path / "helper.py").write_text("\n".join(page(DRAW)))
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    report = axt.run_check("", axt.DEFAULT_GLOBS.split(), [], True)
    assert [(rel, t.missing) for rel, t in report.findings] == [("a.qmd", "xy")]
    assert report.figures == 1
