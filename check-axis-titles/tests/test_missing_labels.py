"""Unit tests for the unlabeled-axis rule of check-axis-titles (gha#2337).

Covers which chunks draw a figure, the ways to label or hide an axis, the
exemption, and which drawing call a finding sits on.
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
X = '\nax.set_xlabel("Weight")'
Y = '\nax.set_ylabel("Horsepower")'
Z = '\nax.set_zlabel("Fuel")'


def page(code: str, opener: str = "```{python}") -> list:
    return f"Text.\n\n{opener}\n{code}\n```\n".split("\n")


def missing(code: str, opener: str = "```{python}", keep=None):
    return [(t.line, t.missing) for t in axt.scan_missing(page(code, opener), keep)]


def axes(code: str) -> str:
    return "".join(found for _, found in missing(code))


# -- what is flagged ----------------------------------------------------------

def test_a_figure_with_no_labels_is_reported_on_its_first_drawing_call():
    assert missing(OPEN + "ax.plot(x, y)\nax.scatter(x, y)") == [(5, "xy")]


def test_only_the_axes_left_out_are_named():
    assert axes(OPEN + "ax.plot(x, y)" + X) == "y"
    assert axes(OPEN + "ax.plot(x, y)" + Y) == "x"
    assert axes(OPEN + "ax.plot(x, y)" + X + Y) == ""


def test_a_3d_figure_needs_a_z_label():
    code = 'ax = plt.figure().add_subplot(projection="3d")\nax.plot_surface(a, b, c)' + X + Y
    assert axes(code) == "z"
    assert axes(code + Z) == ""


def test_pyplot_draws_without_opening_a_figure():
    assert axes("plt.hist(x)") == "xy"


def test_the_lds_figure_with_titles_but_no_vertical_label():
    # lds, _linear-spline-basis_exm.qmd: panel titles stand in for the label.
    assert axes('f, axes = plt.subplots(2, 1)\naxes[0].plot(x, y);\n'
                'axes[0].set_title("f(x)");\naxes[1].set_xlabel("x");') == "y"


# -- ways to label, name, or hide an axis -------------------------------------

@pytest.mark.parametrize("line", [
    "plt.ylabel(name)",
    'fig.supylabel("Horsepower")',
    'ax.set(ylabel="Horsepower")',
    "ax.set(**labels)",
    'ax.set_yticks([1, 2], ["US", "Japan"])',
    "ax.set_yticks([1, 2], labels=regions)",
    "ax.set_yticklabels(regions)",
    "ax.set_yticks([])",
    'plt.yticks([0, 1], ["no", "yes"])',
    "ax.yaxis.set_visible(False)",
    "ax.get_yaxis().set_visible(False)",
    "ax.set_axis_off()",
    'ax.axis("off")',
])
def test_the_vertical_axis_is_settled(line):
    assert axes(OPEN + "ax.plot(x, y)" + X + "\n" + line) == ""


@pytest.mark.parametrize("line", [
    "ax.set_yticks([1, 2])",
    "ax.yaxis.set_visible(True)",
    "ax.legend_.set_visible(False)",
    'ax.axis("equal")',
    "ax.set(title=name)",
    'ax.set_title("Horsepower")',
    'ax.set_xticks([1, 2], ["US", "Japan"])',
])
def test_the_vertical_axis_is_not_settled(line):
    assert axes(OPEN + "ax.plot(x, y)" + X + "\n" + line) == "y"


@pytest.mark.parametrize("draw, left", [
    ('ax.bar(["US", "Japan"], y)', "y"),
    ('ax.bar("US", y)', "y"),
    ('ax.bar([f"{a} cars", f"{b} cars"], y)', "y"),
    ('regions = ["US", "Japan"]\nax.plot(regions, y)', "y"),
    ('ax.barh(["US", "Japan"], y)', "x"),
    ("ax.boxplot(groups, tick_labels=regions)", "y"),
    ("ax.boxplot(groups, labels=regions)", "y"),
    ("ax.boxplot(groups, vert=False, tick_labels=regions)", ""),
    ("ax.bar(regions, y)", "xy"),
    ('ax.plot(x, y, label="US")', "xy"),
    ('ax.plot(x, y, "o")', "xy"),
])
def test_named_categories_label_their_axis(draw, left):
    assert axes(OPEN + draw) == left


# -- what is not judged -------------------------------------------------------

@pytest.mark.parametrize("code", [
    "ax.plot(x, y)",                                      # axes from an earlier chunk
    OPEN + "ax.axhline(0)",                               # a reference line alone
    OPEN + "ax.imshow(image)",                            # a picture
    "fig = plt.figure()\ndf.plot(x='a', y='b')",          # pandas names its axes
    "fig = plt.figure()\ndf.plot.scatter('a', 'b')",
    OPEN + "ax.plot(x, y)\nsns.scatterplot(d, x='a', y='b', ax=ax)",
    OPEN + "levels = ax.contour(a, b, c)\nplt.close()",   # drawn to compute
    "#| eval: false\n" + OPEN + "ax.plot(x, y)",
    "#| include: false\n" + OPEN + "ax.plot(x, y)",
    "fig, ax = plt.subplots(\nax.plot(x, y)",             # not Python
])
def test_a_chunk_that_is_not_judged(code):
    assert missing(code) == []


def test_only_a_chunk_that_runs_is_read():
    code = OPEN + "ax.plot(x, y)"
    assert missing(code, "```python") == []
    assert missing(code, "```{r}") == []
    shown = ["````markdown", *page(code), "````"]
    assert axt.scan_missing(shown, None) == []


# -- exemption and scope ------------------------------------------------------

def test_an_exemption_needs_a_reason_and_a_drawing_call():
    note = "axis-title-ok: the panel titles name the values"
    assert axes(OPEN + f"ax.plot(x, y)  # {note}") == ""
    assert axes(OPEN + f"# {note}\nax.plot(x, y)") == ""
    assert axes(OPEN + f"ax.plot(\n  x, y  # {note}\n)") == ""
    assert axes(OPEN + "ax.plot(x, y)  # axis-title-ok:") == "xy"
    assert axes(OPEN + f"ax.plot(x, y)\nax.legend()\nax.grid()  # {note}") == "xy"


def test_a_figure_is_reported_only_on_a_drawing_call_the_diff_adds():
    code = OPEN + "ax.plot(x, y)\nax.scatter(x, y)\nax.legend()"
    assert missing(code, keep={6}) == [(6, "xy")]
    assert missing(code, keep={4, 7}) == []


def test_the_message_names_each_call_to_add():
    found = axt.scan_missing(page(OPEN + "ax.plot(x, y)"), None)
    message = axt.format_message(found[0])
    assert 'ax.set_xlabel("...") and ax.set_ylabel("...")' in message


def test_run_check_reads_pages_and_not_scripts(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    code = OPEN + "ax.plot(x, y)"
    (tmp_path / "a.qmd").write_text("\n".join(page(code)))
    # A script's docstring can show a chunk, which is not a figure.
    (tmp_path / "helper.py").write_text("\n".join(page(code)))
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    report = axt.run_check("", axt.DEFAULT_GLOBS.split(), [], True)
    assert [(rel, t.missing) for rel, t in report.findings] == [("a.qmd", "xy")]
