#!/usr/bin/env python3
# check-one-function-per-file: allow-multiple
"""Write downloadable stubs of each lab page: the exercises, with no solutions.

For every ``<stem>-lab.qmd`` in the ``--pages`` folder this writes, into ``--out``:

- ``<stem>-stub.qmd``: the exercises with an empty Python chunk after each
- ``<stem>-stub.ipynb``: a Jupyter notebook with one markdown and one empty code cell per exercise
- ``<stem>-stub.py`` and ``<stem>-stub.R``: the exercises as comments above blank space

Only the ``_exr-`` subfiles a lab page includes are read, so a solution
(``_sol-``) can never reach a stub.
It runs as a ``pre-render`` step, so the stubs are rebuilt from the lab page on every render.
Run it from the site's root folder.

A stub is read outside the site, so it gets no render-time text (lds#3167):

- each inline R expression (`` `{r} expr` ``) is replaced by its value,
  computed by ``Rscript`` in the lab page's directory.
  The page's R chunks before it, solutions' included, run first in one environment,
  as knitr runs them, so the expression may name a variable one of them defines (lds#3179).
  Python and Julia chunks do not run, so an expression that reads ``py$x`` fails the build,
  as does any expression that fails, and its message names the R chunks that failed before it;
- each relative link points at the published site, and a link to ``#id`` or ``@id``
  at the page that holds the id;
- a link to ``@site:id`` points at that site's page, as its ``anchor-index.json`` gives it,
  and a bare ``@id`` or ``@site:id`` becomes a link that shows the title;
- each shared math macro (``latex-macros/macros.qmd``) in a math span is expanded,
  so the math reads the same in a notebook, a script or a stand-alone render;
- a citation in brackets is dropped, and one in the text (``@khan2001``)
  becomes its authors and year, from ``references.bib``;
- HTML comments are dropped, since a script would show them;
- a notebook and a script show no ``:::`` line, the fence of a hint's box.
"""

from __future__ import annotations  # `str | None` on the cluster's Python 3.9

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import math_macros

INCLUDE = re.compile(r"^\{\{<\s*include\s+(\S+)\s*>\}\}\s*$")
SITE_URL = re.compile(r"""^\s+site-url:\s*(?:&\S+\s+)?["']?(\S+?)["']?\s*$""", re.MULTILINE)
TITLE = re.compile(r'^title:\s*"?(.*?)"?\s*$', re.MULTILINE)
FENCED_DIV = re.compile(r"^:{3,}[^\n]*\n+", re.MULTILINE)
PAGE_NAME = re.compile(r"[\w./-]+\.qmd")
# A cross-reference in the text, `@id` or `@site:id`. An id starts with its kind and a hyphen.
CROSSREF = re.compile(r"(?<![\w@/.])@((?:[A-Za-z][\w-]*:)?[a-z]+-[\w-]*\w)")
TEXT_CITATION = re.compile(r"(?<![\w@/])@([a-z][\w-]*\d{4}\w*)")
BIB_ENTRY = re.compile(r"^@\w+\{\s*([^,\s]+)\s*,(.*?)^\}", re.MULTILINE | re.DOTALL)
COMMENT = re.compile(r"[ \t]*<!--.*?-->", re.DOTALL)
CITATION = re.compile(r"\s*\[@[^\]]*\]")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
# knitr's inline R, in Quarto's form (`{r} expr`) and the older R Markdown form (`r expr`).
# One line only, and never inside a fence or a code span of two or more backticks
# (`` `r x` `` shows inline R rather than running it), so a chunk's body is not read as inline R.
INLINE_R = re.compile(r"`(?:\{r\}|r)[ \t]+([^`\n]+?)[ \t]*`")
# A fence, or a code span of two or more backticks, closed by a run of the same length.
LITERAL_CODE = re.compile(math_macros.FENCE + r"|(?<!`)(`{2,})(?!`)[^\n]+?(?<!`)\2(?!`)", re.MULTILINE | re.DOTALL)
HTML_VALUE = re.compile(r"</?[A-Za-z]+>|&[A-Za-z]+;")

# Read a manifest of steps, in page order: run each R chunk (CHUNK, a file)
# in one shared environment, as knitr runs a page's chunks, and knit each
# inline expression (EXPR) in a child of it, so its value prints exactly as it
# does on the rendered page and an assignment in it reaches no later expression.
# A chunk that fails is recorded, not fatal: only an expression that then
# fails stops the build, and its message names the chunk errors before it.
R_EVALUATE = r"""
args <- commandArgs(trailingOnly = TRUE)
out <- args[[1]]
errors <- args[[2]]
steps <- readLines(args[[3]], encoding = "UTF-8")
page <- new.env(parent = globalenv())
for (step in steps) {
  kind <- sub("\t.*", "", step)
  payload <- sub("^[^\t]*\t", "", step)
  if (kind == "CHUNK") {
    tryCatch(
      invisible(eval(parse(file = payload, encoding = "UTF-8"), envir = page)),
      error = function(e) {
        cat(basename(payload), ": ", gsub("\n", " ", conditionMessage(e)), "\n",
            sep = "", file = errors, append = TRUE)
      }
    )
    next
  }
  value <- tryCatch(
    knitr::knit(
      text = paste0("`r ", payload, "`"), quiet = TRUE,
      envir = new.env(parent = page)
    ),
    error = function(e) structure(conditionMessage(e), class = "stub_error")
  )
  status <- if (inherits(value, "stub_error")) "ERROR" else "OK"
  cat(status, "\t", gsub("\n", " ", value), "\n", sep = "", file = out, append = TRUE)
}
"""


def evaluate_inline_r(expressions: list[str], cwd: Path,
                      chunks: list[list[str]] | None = None) -> list[str]:
    """The value of each inline R expression, evaluated in ``cwd``.

    ``chunks[i]`` is the R code of the page's chunks that come before
    expression ``i`` and after expression ``i - 1``; they run, in order,
    in one environment that every expression reads from.
    """
    if not expressions:
        return []
    if not shutil.which("Rscript"):
        sys.exit("the lab stubs need Rscript to evaluate the exercises' inline R")
    chunks = chunks if chunks is not None else [[] for _ in expressions]
    # knit writes stray text to stdout after an error, so the values go to a file.
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "values.tsv"
        errors = Path(tmp) / "chunk-errors.txt"
        steps = []
        for i, (expr, before) in enumerate(zip(expressions, chunks)):
            for j, code in enumerate(before):
                path = Path(tmp) / f"chunk-{i}-{j}.R"
                path.write_text(code, encoding="utf-8")
                steps.append(f"CHUNK\t{path}")
            steps.append(f"EXPR\t{expr}")
        manifest = Path(tmp) / "steps.tsv"
        manifest.write_text("\n".join(steps) + "\n", encoding="utf-8")
        result = subprocess.run(
            ["Rscript", "-e", R_EVALUATE, str(out), str(errors), str(manifest)],
            cwd=cwd, capture_output=True, text=True, check=False,
        )
        # Split on "\n" alone: the R side folds only newlines.
        lines = out.read_text().split("\n")[:-1] if out.exists() else []
        chunk_errors = errors.read_text().strip() if errors.exists() else ""
    if result.returncode != 0 or len(lines) != len(expressions):
        sys.exit(f"Rscript failed on the inline R of the lab stubs:\n{result.stderr}")
    values = []
    for expr, line in zip(expressions, lines):
        status, _, value = line.partition("\t")
        if status != "OK":
            context = f" These chunks failed first:\n{chunk_errors}" if chunk_errors else ""
            sys.exit(
                f"inline R `{{r}} {expr}` failed ({value}). "
                "An exercise's inline R may use only what the page's R chunks "
                "before it define, since the lab stubs run those chunks and no others."
                + context
            )
        # knitr writes scientific notation for an HTML page (10<sup>6</sup>, &times;),
        # which no notebook, script comment or math span can show.
        if HTML_VALUE.search(value):
            sys.exit(
                f"inline R `{{r}} {expr}` printed as HTML ({value}), which a stub cannot show. "
                "Format the value in the expression, such as with `format(x, scientific = FALSE)`."
            )
        values.append(value)
    return values


class Target(NamedTuple):
    """What a link to an id lands on."""

    address: str
    title: str


class Site(NamedTuple):
    """Where the site's pages are, on disk and once published."""

    url: str  # no slash at the end
    root: Path
    pages: Path  # the folder of the .qmd pages, relative to ``root``

    def address(self, page: str) -> str:
        """The published address of ``page``, a path relative to ``root``."""
        return f"{self.url}/{re.sub(r'[.]qmd$', '.html', page)}"

    def page_name(self, page: Path) -> str:
        """A page's path relative to ``root``."""
        return (self.pages / page.name).as_posix()


def site_url(root: Path) -> str:
    """The ``site-url`` of the site's Quarto configuration."""
    for name in ("_quarto-website.yml", "_quarto.yml"):
        config = root / name
        match = SITE_URL.search(config.read_text(encoding="utf-8")) if config.exists() else None
        if match:
            return match.group(1).rstrip("/")
    sys.exit("no `site-url:` in _quarto-website.yml or _quarto.yml: pass --site-url")


def raw_bib_field(entry: str, name: str) -> str:
    """One field of a BibTeX entry as written, on one line."""
    match = re.search(rf"^\s*{name}\s*=\s*[{{\"](.*?)[}}\"]\s*,?\s*$", entry, re.MULTILINE | re.DOTALL)
    return " ".join(match.group(1).split()) if match else ""


def without_braces(field: str) -> str:
    """``field`` with its braces and accent commands taken out."""
    return re.sub(r"\\[^A-Za-z\s]|[{}]", "", field)


def family_names(authors: str) -> list[str]:
    """The family name of each author in a raw ``author`` field.

    BibTeX reads a braced part as one piece, so ``{Wikipedia contributors}``
    is a family name, and an ``and`` or a comma inside braces separates nothing.
    """
    hidden = {" ": "\0", ",": "\1"}
    depth = 0
    out = []
    for ch in authors:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        out.append(hidden.get(ch, ch) if depth > 0 else ch)
    family = []
    for author in without_braces("".join(out)).split(" and "):
        name = author.split(",")[0] if "," in author else author.split(" ")[-1]
        family.append(name.replace("\0", " ").replace("\1", ","))
    return family


def short_names(bibliography: Path) -> dict[str, str]:
    """{citation key: its authors and year}, such as ``Khan et al. (2001)``."""
    if not bibliography.exists():
        return {}
    names = {}
    for key, entry in BIB_ENTRY.findall(bibliography.read_text(encoding="utf-8")):
        family = family_names(raw_bib_field(entry, "author"))
        who = f"{family[0]} et al." if len(family) > 2 else " and ".join(family)
        year = without_braces(raw_bib_field(entry, "year"))
        if who and year:
            names[key] = f"{who} ({year})"
    return names


def cite_in_text(text: str, names: dict[str, str]) -> str:
    """``text`` with each key in ``names`` replaced, outside code and web addresses."""
    def named(match: re.Match) -> str:
        return names.get(match.group(1), match.group(0))

    return math_macros.map_prose(text, lambda prose: TEXT_CITATION.sub(named, prose))


def without_fences(text: str) -> str:
    """``text`` without its ``:::`` lines, which only Quarto reads."""
    return FENCED_DIV.sub("", text + "\n").rstrip()


def included(page: Path, target: str, root: Path) -> Path:
    """The file an include names: a leading ``/`` is the site's root, else the page's folder."""
    return root / target[1:] if target.startswith("/") else page.parent / target


def exercise_files(page: Path, root: Path) -> list[Path]:
    """The ``_exr-`` subfiles a lab page includes, in page order."""
    found = []
    for line in page.read_text().splitlines():
        match = INCLUDE.match(line.strip())
        if match and Path(match.group(1)).name.startswith("_exr-"):
            found.append(included(page, match.group(1), root))
    return found


# An executable R chunk, ```{r} or ```{r label, opt = x}, closed by a run of the same length.
R_CHUNK = re.compile(r"^(`{3,})\{r(?:[ ,}][^\n]*)?\n(.*?)^\1[ \t]*$", re.MULTILINE | re.DOTALL)
NO_EVAL = re.compile(r"^#\|\s*eval:\s*false\s*$|eval\s*=\s*(?:FALSE|F)\b", re.MULTILINE)


def page_steps(page: Path, root: Path) -> list[tuple[str, object]]:
    """The page's R chunks and exercises, in page order.

    Each step is ``("chunk", code)`` or ``("exercise", path)``.
    Includes are expanded recursively, each resolved against the page's
    directory, as Quarto resolves a nested include; a chunk an exercise
    file holds comes after that exercise.
    """
    steps: list[tuple[str, object]] = []

    def walk(text: str) -> None:
        prose: list[str] = []

        def flush() -> None:
            block = "\n".join(prose) + "\n"
            for chunk in R_CHUNK.finditer(block):
                header = block[chunk.start():block.index("\n", chunk.start())]
                if not (NO_EVAL.search(header) or NO_EVAL.search(chunk.group(2))):
                    steps.append(("chunk", chunk.group(2)))
            prose.clear()

        for line in text.split("\n"):
            match = INCLUDE.match(line.strip())
            if not match:
                prose.append(line)
                continue
            flush()
            path = included(page, match.group(1), root)
            if path.name.startswith("_exr-"):
                steps.append(("exercise", path))
            walk(path.read_text())
        flush()

    walk(page.read_text())
    return steps


def chunks_before_exercises(page: Path, files: list[Path], root: Path) -> list[list[str]]:
    """For each exercise in ``files``, the R chunks after the previous one and before it."""
    before: dict[Path, list[str]] = {}
    pending: list[str] = []
    for kind, value in page_steps(page, root):
        if kind == "chunk":
            pending.append(value)
        else:
            before[value] = pending
            pending = []
    return [before.get(path, []) for path in files]


ID = re.compile(
    r"\{[^{}\n]*?#([A-Za-z][\w-]*)"  # {#id} on a div, a heading or a span
    r"|^#\|\s*(?:lst-)?label:\s*[\"']?([\w-]+)", re.MULTILINE)  # a chunk's label


DIV_TITLE = re.compile(r"[^\n]*\}[ \t]*\n\s*#{2,6}[ \t]+(.+?)[ \t]*(?:\{[^{}]*\})?[ \t]*$", re.MULTILINE)


def title_from_id(id_: str) -> str:
    """The words of an id, for one whose title is not known: ``exm-two-sites`` is "two sites"."""
    return id_.partition("-")[2].replace("-", " ") or id_


def id_targets(site: Site) -> dict[str, Target]:
    """{id: where a link to the id lands on this site}.

    That is the id's home, the page whose own file or subfile folder
    (``_subfiles/<page>/``) writes it, else the first page that holds it,
    in the order that the site's configuration names them.
    """
    order: dict[str, int] = {}
    for config in ("_quarto-website.yml", "_quarto.yml"):
        path = site.root / config
        for name in PAGE_NAME.findall(path.read_text(encoding="utf-8")) if path.exists() else ():
            order.setdefault(name, len(order))
    first: dict[str, Target] = {}
    home: dict[str, Target] = {}
    texts: dict[Path, str] = {}

    def walk(page: Path, path: Path, name: str, above: tuple) -> None:
        if path in above or not path.exists():
            return
        text = texts.setdefault(path, path.read_text(encoding="utf-8"))
        at_home = not above or page.stem in path.parent.parts
        for match in ID.finditer(text):
            id_ = match.group(1) or match.group(2)
            title = DIV_TITLE.match(text, match.start())
            target = Target(f"{site.address(name)}#{id_}",
                            title.group(1) if title else title_from_id(id_))
            first.setdefault(id_, target)
            if at_home:
                home.setdefault(id_, target)
        for line in text.splitlines():
            match = INCLUDE.match(line.strip())
            if match:
                walk(page, included(page, match.group(1), site.root), name, (*above, path))

    pages = (site.root / site.pages).glob("[!_]*.qmd")
    for page in sorted(pages, key=lambda p: (order.get(site.page_name(p), len(order)), p.name)):
        walk(page, page, site.page_name(page), ())
    return first | home


def other_site_target(label: str) -> Target:
    """Where ``site:id`` lands, from that site's published index."""
    # The sites keep both scripts in `tools/`; gha keeps each in its own folder.
    sys.path.append(str(Path(__file__).resolve().parents[1] / "build-dependency-graph"))
    try:
        import build_dependency_graph
    except ImportError:
        sys.exit(f"@{label} is on another site, and build_dependency_graph.py, which finds it, is missing: "
                 "add the `dependency-graph` bundle to sync-site-scaffolding.yml")

    name, _, id_ = label.partition(":")
    found = build_dependency_graph.indexed_target(name, id_, {}, Path(".quarto/cross-site-xrefs"))
    if found:
        return Target(found[1]["url"], found[1]["title"] or title_from_id(id_))
    print(f"warning: {name}'s anchor index has no {id_}, so a lab stub links that site's home page",
          file=sys.stderr)
    return Target(build_dependency_graph.SITE_URL % name, title_from_id(id_))


def find_target(label: str, page_address: str, ids: dict[str, Target]) -> Target:
    """Where ``id`` or ``site:id`` lands. An id that no page writes goes to the lab page."""
    if ":" in label:
        return other_site_target(label)
    return ids.get(label) or Target(f"{page_address}#{label}", title_from_id(label))


def absolute_link(match: re.Match, site: Site, page: str, ids: dict[str, Target]) -> str:
    """Point a relative link at the published site, so it works from a download."""
    text, target = match.groups()
    if re.match(r"[a-z]+://|mailto:", target):
        return match.group(0)
    if target[0] in "#@":
        return f"[{text}]({find_target(target[1:], site.address(page), ids).address})"
    target, _, anchor = target.partition("#")
    # A leading / is the site's root, as in `included`.
    page_path = target[1:] if target.startswith("/") else (site.pages / target).as_posix()
    address = site.address(page_path)
    return f"[{text}]({address}{'#' + anchor if anchor else ''})"


def exercise_id(path: Path) -> str:
    return re.search(r"#(exr-[a-z0-9-]+)", path.read_text()).group(1)


def exercise_text(path: Path, numbers: dict[str, int], site: Site, page: str,
                  ids: dict[str, Target]) -> str:
    """An exercise as stand-alone Markdown: no div fence, citations or relative links."""
    lines = path.read_text().strip().splitlines()
    if lines and lines[0].startswith(":::") and lines[-1].strip() == ":::":
        lines = lines[1:-1]
    text = "\n".join(lines).strip()
    text = math_macros.map_prose(text, lambda prose: COMMENT.sub("", prose)).strip()
    text = CITATION.sub("", text)
    # A solution id names the exercise it solves, so point at that exercise (lds#2173).
    text = re.sub(
        r"@(?:exr|sol)-([a-z0-9-]+)",
        lambda m: f"Exercise {numbers['exr-' + m.group(1)]}" if "exr-" + m.group(1) in numbers else m.group(0),
        text)
    text = LINK.sub(lambda m: absolute_link(m, site, page, ids), text)

    def titled_link(match: re.Match) -> str:
        target = find_target(match.group(1), site.address(page), ids)
        return f"[{target.title}]({target.address})"

    return math_macros.map_prose(text, lambda prose: CROSSREF.sub(titled_link, prose))


def fill_inline_r(texts: list[str], cwd: Path, evaluate,
                  chunks_before: list[list[str]] | None = None) -> list[str]:
    """Replace each inline R expression in ``texts`` with its value.

    ``chunks_before[k]`` is the R code that runs after text ``k - 1`` and before text ``k``.
    """
    def outside_code(text: str) -> list[tuple[bool, str]]:
        pieces, i = [], 0
        for code in LITERAL_CODE.finditer(text):
            pieces += [(True, text[i:code.start()]), (False, code.group(0))]
            i = code.end()
        return pieces + [(True, text[i:])]

    split = [outside_code(text) for text in texts]
    expressions, chunks, pending = [], [], []
    for k, pieces in enumerate(split):
        pending += chunks_before[k] if chunks_before else []
        for prose, piece in pieces:
            for m in INLINE_R.finditer(piece) if prose else ():
                expressions.append(m.group(1))
                chunks.append(pending)
                pending = []
    # An evaluator is called with the chunks only when there are some to run.
    if any(chunks):
        values = iter(evaluate(expressions, cwd, chunks=chunks))
    else:
        values = iter(evaluate(expressions, cwd))
    return ["".join(INLINE_R.sub(lambda m: next(values), piece) if prose else piece
                    for prose, piece in pieces)
            for pieces in split]


def comment_block(text: str, prefix: str) -> str:
    return "\n".join((prefix + " " + line).rstrip() for line in text.splitlines())


def build(page: Path, out: Path, macros: dict, site: Site,
          evaluate=evaluate_inline_r, citations: dict[str, str] | None = None) -> list[Path]:
    title = TITLE.search(page.read_text()).group(1)
    files = exercise_files(page, site.root)
    if not files:
        sys.exit(f"{page}: no _exr- includes found")
    numbers = {exercise_id(p): i for i, p in enumerate(files, 1)}
    # Only a lab that names an id without its page pays for reading every page's ids.
    named = any(re.search(r"\]\(#|@[a-z]+-", p.read_text()) for p in files)
    ids = id_targets(site) if named else {}
    name = site.page_name(page)
    exercises = [cite_in_text(exercise_text(p, numbers, site, name, ids), citations or {})
                 for p in files]
    # Inline R goes first, so a value inside math leaves the math span whole.
    # The page's chunks run only for a page whose exercises hold inline R.
    has_inline_r = any(INLINE_R.search(text) for text in exercises)
    chunks = chunks_before_exercises(page, files, site.root) if has_inline_r else None
    exercises = fill_inline_r(exercises, page.parent, evaluate, chunks)
    kept = set()
    exercises = [math_macros.expand_math(text, macros, kept) for text in exercises]
    if kept:
        print(f"{page}: kept {', '.join(sorted(kept))} unexpanded: "
              "the expansion holds a $ that would end the math span", file=sys.stderr)
    stem = page.stem
    out.mkdir(parents=True, exist_ok=True)
    note = f"Stub of the {title} page: the exercises, without the solutions. Solutions: {site.address(name)}"

    qmd = ['---', f'title: "{title} (stub)"', 'format: html', '---', '', note, '']
    for text in exercises:
        qmd += [text, '', '```{python}', '# your code here', '```', '']
    exercises = [without_fences(text) for text in exercises]
    cells = [{"cell_type": "markdown", "metadata": {}, "source": note}]
    for text in exercises:
        cells.append({"cell_type": "markdown", "metadata": {}, "source": text})
        cells.append({"cell_type": "code", "metadata": {}, "execution_count": None,
                      "outputs": [], "source": ""})
    notebook = {"cells": cells, "nbformat": 4, "nbformat_minor": 5,
                "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                            "name": "python3"}}}
    py = [comment_block(note, "#"), ""]
    r = [comment_block(note, "#"), ""]
    for i, text in enumerate(exercises, 1):
        for script in (py, r):
            script += [comment_block(f"Exercise {i}", "#"), comment_block(text, "#"), "", "", ""]

    written = {
        f"{stem}-stub.qmd": "\n".join(qmd),
        f"{stem}-stub.ipynb": json.dumps(notebook, indent=1) + "\n",
        f"{stem}-stub.py": "\n".join(py),
        f"{stem}-stub.R": "\n".join(r),
    }
    paths = []
    for name, content in written.items():
        path = out / name
        path.write_text(content)
        paths.append(path)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pages", default="chapters", type=Path, help="the folder of the lab pages")
    parser.add_argument("--out", type=Path, help="default: `lab-stubs` in the pages folder")
    parser.add_argument("--macros", default="latex-macros/macros.qmd", type=Path)
    parser.add_argument("--bibliography", default="references.bib", type=Path)
    parser.add_argument("--site-url", help="default: `site-url` in the site's Quarto configuration")
    args = parser.parse_args()
    pages = sorted(args.pages.glob("*-lab.qmd"))
    if not pages:
        sys.exit(f"no *-lab.qmd pages in {args.pages}")
    root = Path(".")
    site = Site((args.site_url or site_url(root)).rstrip("/"), root, args.pages)
    macros = math_macros.load_macros(args.macros)
    citations = short_names(args.bibliography)
    for page in pages:
        for path in build(page, args.out or args.pages / "lab-stubs", macros, site,
                          citations=citations):
            print(path)


if __name__ == "__main__":
    main()
