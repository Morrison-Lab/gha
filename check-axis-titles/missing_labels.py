# check-one-function-per-file: allow-multiple
r"""Find matplotlib figures whose code labels no x, y, or (in 3D) z axis (gha#2337).

matplotlib draws no axis label unless the code asks for one. ggplot2, plotnine,
seaborn, and plotly express fall back to a column name, so they are not read here.

A figure is one ``{python}`` chunk that opens a figure and calls a drawing method
with data, such as ``ax.plot(x, y)``. An axis counts as labeled when the chunk

- sets its label (``set_xlabel()``, ``plt.xlabel()``, ``supxlabel()``, or an
  ``xlabel=`` argument),
- names its ticks (``set_xticks(positions, names)``, ``set_xticklabels()``,
  ``tick_labels=``, or data drawn at quoted names), or
- hides it (``set_axis_off()``, ``axis("off")``, ``set_visible(False)``, or no ticks).

The chunk is judged as a whole, so a label on one panel covers the others.
A chunk that hands its axes to another function (``ax=``) or unpacks arguments
into ``set()`` is not judged, since the label can come from there. Neither is one
that calls ``plt.close()``, since it draws to compute or to save a file.
Stdlib only.
"""

import ast
import re
from typing import Iterator, List, NamedTuple, Optional, Set

DRAWING = {
    "bar", "barh", "boxplot", "contour", "contourf", "errorbar", "fill_between",
    "fill_betweenx", "hexbin", "hist", "hist2d", "loglog", "pcolormesh", "plot",
    "plot_surface", "plot_wireframe", "quiver", "scatter", "semilogx", "semilogy",
    "stackplot", "stem", "step", "violinplot",
}
OPENING = {"add_subplot", "axes", "figure", "gca", "subplot", "subplot_mosaic", "subplots"}
# Drawing methods whose categories run along the vertical axis.
SIDEWAYS = {"barh", "fill_betweenx"}
LABEL_RE = re.compile(r"(?:set_|sup)?([xyz])label")
TICK_NAMES_RE = re.compile(r"set_([xyz])ticklabels")
TICKS_RE = re.compile(r"(?:set_)?([xyz])ticks")


class Unlabeled(NamedTuple):
    axes: str          # the axes with no label, such as "xy"
    lines: List[int]   # first line of each drawing call, counted within the chunk
    marks: Set[int]    # lines on which an exemption comment counts


def method(call: ast.Call) -> str:
    """The last name of the called function: "plot" for ``ax[0].plot()``."""
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def owner(call: ast.Call) -> str:
    """The name before the last dot: "plt" for ``plt.plot()``, "xaxis" for ``ax.xaxis.f()``."""
    value = getattr(call.func, "value", None)
    if isinstance(value, ast.Call):
        return method(value)
    return value.attr if isinstance(value, ast.Attribute) else getattr(value, "id", "")


def is_drawing(call: ast.Call) -> bool:
    """A drawing method given data, which leaves out pandas' ``df.plot()``, ``df.plot.bar()``."""
    return (isinstance(call.func, ast.Attribute) and method(call) in DRAWING
            and bool(call.args) and owner(call) not in ("plot", "sns"))


def is_false(node: Optional[ast.AST]) -> bool:
    """``False`` or ``"off"``, as matplotlib's switches take them."""
    return isinstance(node, ast.Constant) and node.value in (False, "off")


def is_names(node: ast.AST) -> bool:
    """A quoted string, or a list or tuple that holds one."""
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(map(is_names, node.elts))
    return isinstance(node, ast.JoinedStr) or (
        isinstance(node, ast.Constant) and isinstance(node.value, str))


def name_variables(tree: ast.AST) -> Set[str]:
    """The variables that a chunk sets to quoted names, as in ``steps = ["prior"]``."""
    return {target.id for node in ast.walk(tree)
            if isinstance(node, ast.Assign) and is_names(node.value)
            for target in node.targets if isinstance(target, ast.Name)}


def category_axis(call: ast.Call) -> str:
    """The axis a call's categories run along; both when the call may turn the plot."""
    if any(word.arg in ("orientation", "vert") for word in call.keywords):
        return "xy"
    return "y" if method(call) in SIDEWAYS else "x"


def axes_settled_by(call: ast.Call, variables: Set[str]) -> Set[str]:
    """The axes that one call labels, names the ticks of, or hides.

    ``variables`` holds the names of the variables set to quoted names.
    """
    name = method(call)
    words = {word.arg: word.value for word in call.keywords}
    settled = {m.group(1) for m in map(LABEL_RE.fullmatch, [name, *filter(None, words)]) if m}
    if name == "set" and None in words or name == "set_axis_off":
        settled |= set("xyz")
    if name == "axis" and any(map(is_false, call.args)):
        settled |= set("xyz")
    if name == "set_visible" and any(map(is_false, call.args)):
        settled |= set(re.findall(r"([xyz])axis$", owner(call)))
    named = TICK_NAMES_RE.fullmatch(name)
    ticks = TICKS_RE.fullmatch(name)
    if named:
        settled.add(named.group(1))
    if ticks:
        none = bool(call.args) and isinstance(call.args[0], ast.List) and not call.args[0].elts
        if none or len(call.args) > 1 or "labels" in words:
            settled.add(ticks.group(1))
    if is_drawing(call) and (
            is_names(call.args[0]) or getattr(call.args[0], "id", "") in variables
            or "tick_labels" in words
            or name == "boxplot" and "labels" in words):
        settled |= set(category_axis(call))
    return settled


def unlabeled_axes(tree: ast.AST) -> Optional[Unlabeled]:
    """The axes that a chunk's figure leaves with no label, or None."""
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    drawings = [call for call in calls if is_drawing(call)]
    opens = any(method(call) in OPENING for call in calls)
    if not drawings or not (opens or any(owner(call) == "plt" for call in drawings)):
        return None
    handed_over = any(word.arg == "ax" for call in calls for word in call.keywords)
    if handed_over or any(method(call) == "close" and owner(call) == "plt" for call in calls):
        return None
    in_3d = any(isinstance(node, ast.Constant) and node.value == "3d" for node in ast.walk(tree))
    variables = name_variables(tree)
    missing = set("xyz" if in_3d else "xy").difference(
        *(axes_settled_by(call, variables) for call in calls))
    if not missing:
        return None
    lines = sorted({call.lineno for call in drawings})
    marks = {number for call in drawings
             for number in range(call.lineno - 1, (call.end_lineno or call.lineno) + 1)}
    return Unlabeled("".join(sorted(missing)), lines, marks)


def unlabeled_figures(lines: List[str], chunks) -> Iterator[Unlabeled]:
    """Each chunk of a page with an unlabeled axis; ``chunks`` is check-nested-python-calls."""
    for first, code in chunks.python_chunks(lines):
        if any(re.match(r"\s*#\|\s*(?:eval|include):\s*false\b", line) for line in code):
            continue  # draws nothing a reader sees
        tree = chunks.parse_chunk(code)
        found = unlabeled_axes(tree) if tree else None
        if found:
            shift = first - 1
            yield found._replace(lines=[n + shift for n in found.lines],
                                 marks={n + shift for n in found.marks})
