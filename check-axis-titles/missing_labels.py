# check-one-function-per-file: allow-multiple
r"""Find matplotlib figures whose code labels no x, y, or (in 3D) z axis (gha#2337).

matplotlib draws no axis label unless the code asks for one. ggplot2, plotnine,
seaborn, and plotly express fall back to a column name, so they are not read here.

A figure is one ``{python}`` chunk that opens a figure through ``plt`` and draws
data on it, as ``ax.plot(x, y)`` does. A finding fails a pull request, so the rule
prefers a miss to a false alarm. An axis passes when the chunk

- names its label, ticks, or axis object anywhere (``set_xlabel()``, ``supxlabel()``,
  ``xlabel=``, ``set_xticks()``, ``ax.xaxis``),
- hides it (``set_axis_off()``, ``axis("off")``), or
- draws at named positions (``ax.plot(["US", "Japan"], y)``, or a bar chart whose
  positions are not plainly numbers).

The chunk is judged as a whole, so a label on one panel covers the others.
Labels can also come from code that the check cannot follow, in more ways than a
list could hold. So ``is_plain()`` accepts one form of chunk, whose every call
statement acts on the figure itself, and leaves any other chunk unread.
Stdlib only.
"""

import ast
import builtins
import re
from typing import Iterator, List, NamedTuple, Set, Tuple

DRAWING = {
    "bar", "barh", "boxplot", "contour", "contourf", "errorbar", "fill_between",
    "fill_betweenx", "hexbin", "hist", "hist2d", "loglog", "pcolormesh", "plot",
    "plot_surface", "plot_wireframe", "quiver", "scatter", "semilogx", "semilogy",
    "stackplot", "stem", "step", "violinplot",
}
OPENING = {
    "add_subplot", "axes", "figure", "gca", "inset_axes", "subplot", "subplot2grid",
    "subplot_mosaic", "subplots", "twinx", "twiny",
}
# Drawing methods whose categories run along the vertical axis.
SIDEWAYS = {"barh", "fill_betweenx"}
BARS = {"bar", "barh"}
# Builtins that set an attribute by name, which can be a label.
BY_NAME = {"getattr", "setattr"}
# Methods of Python's own containers, which draw nothing.
CONTAINER_METHODS = {*dir(dict), *dir(list), *dir(set)}
# Text placed by hand can stand in for a label, and an image needs none.
UNREAD = {"figtext", "imshow", "matshow", "text"}
# Another library's plot, which labels its own axes: df.plot(), RocCurveDisplay.
OTHER_PLOT_RE = re.compile(r"display|plot|seaborn|\bsns\b", re.IGNORECASE)
AXIS_WORD_RE = re.compile(r"(?:\w*_|sup)?([xyz])(?:label|tick|axis)\w*")
TICK_LABEL_SIDES = {"labelbottom": "x", "labelleft": "y"}
HIDDEN_CHUNK_RE = re.compile(
    r"\s*#\|\s*(?:eval|include|output|fig-show)\s*:\s*(?:false|hide)\b", re.IGNORECASE)


class Figure(NamedTuple):
    axes: str          # the axes with no label, such as "xy"; empty when all pass
    lines: List[int]   # the lines of the drawing calls, counted within the chunk
    marks: Set[int]    # lines on which an exemption comment counts


def method(call: ast.Call) -> str:
    """The last name of the called function: "plot" for ``ax[0].plot()``."""
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def root(node: ast.AST) -> str:
    """The name an expression starts from: "axs" for ``axs.flat[0].plot()``."""
    while isinstance(node, (ast.Attribute, ast.Call, ast.Subscript)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return getattr(node, "id", "")


def calls_in(node: ast.AST) -> List[ast.Call]:
    return [part for part in ast.walk(node) if isinstance(part, ast.Call)]


def names_in(node: ast.AST) -> Set[str]:
    return {part.id for part in ast.walk(node) if isinstance(part, ast.Name)}


def opens_figure(node: ast.AST, figures: Set[str]) -> bool:
    """An expression that makes a figure or its axes, or picks from ones already made."""
    calls = calls_in(node)
    return any(method(call) in OPENING and root(call) in figures for call in calls) or (
        root(node) in figures - {"plt"} and {method(call) for call in calls} <= {"flatten", "ravel"})


def loop_pairs(target: ast.AST, source: ast.AST) -> Iterator[Tuple[ast.AST, ast.AST]]:
    """Each loop variable with what it runs over, through ``zip()`` and ``enumerate()``."""
    name = method(source) if isinstance(source, ast.Call) else ""
    if name not in ("enumerate", "zip") or not isinstance(target, ast.Tuple):
        yield target, source
        return
    parts = target.elts if name == "zip" else target.elts[1:]
    for part, values in zip(parts, source.args):
        yield from loop_pairs(part, values)


def figure_names(tree: ast.AST) -> Set[str]:
    """``plt`` and the variables that hold a figure or its axes, in reading order."""
    figures = {"plt"}
    bindings = [node for node in ast.walk(tree)
                if isinstance(node, (ast.Assign, ast.For, ast.comprehension))]
    for node in sorted(bindings, key=lambda node: getattr(node, "target", node).lineno):
        if isinstance(node, ast.Assign):
            if opens_figure(node.value, figures):
                figures |= set().union(*map(names_in, node.targets))
            continue
        for target, source in loop_pairs(node.target, node.iter):
            if names_in(source) & figures - {"plt"}:
                figures |= names_in(target)
    return figures


def holds_names(node: ast.AST) -> bool:
    """An expression with a quoted string in it, other than a column's name in brackets."""
    if isinstance(node, ast.Subscript):
        return holds_names(node.value)
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    return any(map(holds_names, ast.iter_child_nodes(node)))


def is_numbers(node: ast.AST) -> bool:
    """A number, a list of numbers, or a call to ``range()``, ``arange()``, or ``linspace()``."""
    if isinstance(node, (ast.List, ast.Tuple)):
        return all(map(is_numbers, node.elts))
    if isinstance(node, ast.Call):
        return method(node) in {"arange", "linspace", "range"}
    return isinstance(node, ast.Constant)


def name_variables(tree: ast.AST) -> Set[str]:
    """The variables that a chunk sets to quoted names, as in ``steps = ["prior"]``."""
    return set().union(*(names_in(target) for node in ast.walk(tree)
                         if isinstance(node, ast.Assign) and holds_names(node.value)
                         for target in node.targets))


def named_axes(call: ast.Call, variables: Set[str]) -> Set[str]:
    """The axes along which a drawing call has names; both when the call may turn the plot."""
    words = {word.arg for word in call.keywords}
    along, across = "yx" if method(call) in SIDEWAYS else "xy"
    # A lone string in second place is a line format, as in plot(y, "o").
    data = [(along, call.args[0])] + [
        (across, arg) for arg in call.args[1:2] if not isinstance(arg, ast.Constant)]
    named = {axis for axis, arg in data
             if holds_names(arg) or getattr(arg, "id", "") in variables}
    if (method(call) in BARS and not is_numbers(call.args[0])
            or words & {"labels", "tick_labels"}):
        named.add(along)
    return set("xy") if named and words & {"orientation", "vert"} else named


def hides_axes(call: ast.Call) -> bool:
    """``ax.set_axis_off()``, ``ax.axis("off")``, or ``ax.axis(visible=False)``."""
    values = [*call.args, *(word.value for word in call.keywords)]
    values = [getattr(value, "value", None) for value in values]
    off = any(value is False or value == "off" for value in values)
    return method(call) == "set_axis_off" or method(call) == "axis" and off


def mentioned_axes(tree: ast.AST) -> Set[str]:
    """The axes whose label, ticks, or axis object a method, argument, or string names."""
    words = [getattr(node, field, None) for node in ast.walk(tree)
             for field in ("attr", "arg", "value")]
    words = [word for word in words if isinstance(word, str)]
    found = {match.group(1) for match in map(AXIS_WORD_RE.fullmatch, words) if match}
    return found | {TICK_LABEL_SIDES[word] for word in words if word in TICK_LABEL_SIDES}


def projections(tree: ast.AST) -> List[object]:
    """The value of each ``projection=`` argument or dictionary entry."""
    values = [node.value for node in ast.walk(tree)
              if isinstance(node, ast.keyword) and node.arg == "projection"]
    values += [value for node in ast.walk(tree) if isinstance(node, ast.Dict)
               for key, value in zip(node.keys, node.values)
               if getattr(key, "value", None) == "projection"]
    return [getattr(value, "value", None) for value in values]


def may_label(call: ast.Call, figures: Set[str]) -> bool:
    """A call through which code that the check does not follow can label the axes."""
    name = method(call)
    if root(call) in figures:
        # plt.close() means the figure is drawn to compute, or to save a file.
        unpacks = None in {word.arg for word in call.keywords}
        return name in UNREAD | {"close"} or unpacks and (name in OPENING or name == "set")
    if isinstance(call.func, ast.Name) and hasattr(builtins, name) and name not in BY_NAME:
        return False
    values = [*call.args, *(word.value for word in call.keywords)]
    return bool(OTHER_PLOT_RE.search(ast.unparse(call.func))) or any(
        names_in(value) & figures for value in values)


def is_plain(tree: ast.AST, calls: List[ast.Call], figures: Set[str]) -> bool:
    """Whether the chunk's own code decides its labels, and it has x and y axes."""
    polar = any(word.arg == "polar" for call in calls for word in call.keywords)
    statements = [node.value for node in ast.walk(tree)
                  if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)]
    on_figure = all(root(call) in figures or method(call) in CONTAINER_METHODS
                    or hasattr(builtins, method(call)) for call in statements)
    return on_figure and not polar and set(projections(tree)) <= {"3d"} and not any(
        may_label(call, figures) for call in calls)


def read_figure(tree: ast.AST, code: List[str]) -> Iterator[Figure]:
    """The chunk's figure, when it draws one that the check can judge."""
    calls, figures = calls_in(tree), figure_names(tree)
    in_functions = {call for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                    for call in calls_in(node)}
    drawings = [call for call in calls
                if method(call) in DRAWING and isinstance(call.func, ast.Attribute)
                and call.args and root(call) in figures and call not in in_functions]
    if not drawings or not is_plain(tree, calls, figures):
        return
    variables = name_variables(tree)
    passed = mentioned_axes(tree).union(*(named_axes(call, variables) for call in drawings))
    if any(map(hides_axes, calls)):
        passed = set("xyz")
    lines = {number for call in drawings
             for number in range(call.lineno, (call.end_lineno or call.lineno) + 1)}
    above = {number - 1 for number in lines
             if number > 1 and code[number - 2].lstrip().startswith("#")}
    wanted = "xyz" if projections(tree) else "xy"
    yield Figure("".join(axis for axis in wanted if axis not in passed), sorted(lines), lines | above)


def figures_in(lines: List[str], chunks) -> Iterator[Figure]:
    """Each figure of a page that the check judges; ``chunks`` is check-nested-python-calls."""
    for first, code in chunks.python_chunks(lines):
        tree = chunks.parse_chunk(code)
        if not tree or any(map(HIDDEN_CHUNK_RE.match, code)):
            continue  # not Python, or it draws nothing a reader sees
        shift = first - 1
        for figure in read_figure(tree, code):
            yield figure._replace(lines=[n + shift for n in figure.lines],
                                  marks={n + shift for n in figure.marks})
