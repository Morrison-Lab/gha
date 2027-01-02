# make-lab-stubs

Writes downloadable stubs of a site's lab pages: the exercises, with no solutions.
For each `<stem>-lab.qmd` page it writes `<stem>-lab-stub.qmd`, `.ipynb`, `.py`, and `.R`.
Only the `_exr-` subfiles that the page includes are read, so a solution cannot reach a stub.

The script started in `Morrison-Lab/lds`, and moved here so that other sites can use it
([sds#761](https://github.com/Morrison-Lab/sds/issues/761)).

## Use in a Quarto website

1. Name the `lab-stubs` bundle in the site's `sync-site-scaffolding.yml`, beside `dependency-graph`:

   ```yaml
   bundles: |
     notes-site
     dependency-graph
     lab-stubs
   ```

   The sync copies the scripts and their tests into `tools/`.
   The script reads other sites' ids with `build_dependency_graph.py`, so the site needs the `dependency-graph` bundle too.

2. Run it before the render, and ignore its output in git:

   ```yaml
   project:
     pre-render:
       - python3 tools/make_lab_stubs.py
   ```

   A site whose pages sit at the repository root adds `--pages .` to the command.
   The stubs go into `lab-stubs/` in the pages folder, unless `--out` names another one.

3. List each stub under `resources:` in the lab page's front matter, and link it from the page.

## What it needs

- The `latex-macros` submodule, whose macros it expands in the exercises' math.
- `Rscript` with knitr, only when an exercise holds inline R.
- A `site-url` in `_quarto-website.yml` or `_quarto.yml`, or `--site-url`.

The comment at the top of `make_lab_stubs.py` lists what changes between an exercise and its stub.
