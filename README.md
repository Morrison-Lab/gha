# Morrison-Lab/gha

Central, reusable GitHub Actions for d-morrison / UCD-SERG / ucdavis R-package
and Quarto repositories. Modeled on
[`r-lib/actions`](https://github.com/r-lib/actions) and
[`easystats/workflows`](https://github.com/easystats/workflows): repos call a
reusable workflow with a tiny stub instead of carrying their own copy.

This repo is **public** so it can be referenced from repositories across the
`d-morrison`, `ucdavis`, `UCD-SERG`, `UCLA-PHP`, and `UCD-IDDRC` owners.

## How it works

Each capability is shipped as two layers:

- **Composite action** (e.g. `check-bibliography-dois/action.yml`) -- bundles the
  real steps and any helper script. Referenced as
  `Morrison-Lab/gha/<name>@vN` (the major tag that capability currently
  recommends -- see [Versioning](#versioning) below).
- **Reusable workflow** (`.github/workflows/<name>.yml`, `on: workflow_call`) --
  wraps the composite, declares permissions, and checks out the caller's repo.
  This is what consumer repos target.

A consumer repo adds a small caller stub (see [`examples/`](examples)):

```yaml
name: Check Bibliography DOIs
on:
  push: { branches: [main] }
  pull_request:
  workflow_dispatch:
permissions: {}

jobs:
  check:
    permissions:
      contents: read
    uses: Morrison-Lab/gha/.github/workflows/check-bibliography-dois.yml@v3
```

Pin to the major tag that capability currently recommends (`@v3` in the
example above) -- see [Versioning](#versioning) below for the full breakdown,
since it varies per capability rather than defaulting uniformly to `@v1`. Do
not reference `@main` from consumers.

## Available reusable workflows

| Workflow | Purpose | Key inputs |
|---|---|---|
| `check-ai-tells.yml` | Scan narrative prose in Markdown and Quarto files for AI-generated tell density and rhetorical markers | `paths`, `paths-ignore`, `base-ref`, `threshold`, `ignore-tells`, `fail` |
| `check-bibliography-dois.yml` | Validate book/article BibTeX entries have resolvable DOIs matching CrossRef metadata | `exclude-keys`, `include-submodules`, `install-quarto`, `no-metadata-check`, `preinstalled-toolchain` |
| `check-formatting.yml` | Fail when any `.R`/`.r` file would be rewritten by Air, Posit's R formatter (Rust; no R session). Check-only | `version`, `path` |
| `check-code-similarity.yml` | Flag code highly similar to a caller-supplied corpus of prior submissions, using JPlag. Computed entirely on the runner --- nothing is uploaded. Warns rather than fails by default, since shared skeleton code and common idioms raise similarity legitimately | `corpus-path`, `language`, `threshold`, `fail`, `base-code-path` |
| `check-duplicate-roxygen.yml` | Check for duplicate roxygen parameter documentation across R code files and recommend consolidation using `@inheritParams` and/or `@inheritDotParams` | `path`, `paths-ignore`, `extensions`, `min-desc-length`, `base-ref`, `fail`, `python-version` |
| `check-junk-files.yml` | Fail when the repository **tracks** operating-system or editor detritus (`.DS_Store`, AppleDouble `._*`, `.Rhistory`, `.RData`, `Thumbs.db`), naming the `git rm --cached` fix and the global-gitignore / `usethis::git_vaccinate()` fix that stops it recurring | `patterns`, `paths-ignore`, `fail` |
| `check-math-definitions.yml` | Check for duplicate, divergent, or colliding mathematical definitions and theorems across Quarto/Markdown files and sibling repositories | `path`, `paths`, `repos`, `paths-ignore`, `extensions`, `prefixes`, `check-titles`, `fail`, `python-version` |
| `check-merge-drops.yml` | Report content a merge commit silently dropped: lines either side added since the merge base that appear nowhere in the merge's tree, the signature of a conflict resolved by keeping one side of a whole file (warn-only by default) | `python-version`, `globs`, `paths-ignore`, `min-length`, `similarity`, `fail` |
| `check-non-standard-chars.yml` | Detect curly quotes, en/em dashes, and the multiplication sign in `.qmd`, `.R`, and `.md` files | `python-version`, `extensions` |
| `check-one-function-per-file.yml` | Enforce the one-function-definition-per-file rule across repository code files (`.R`, `.py`, `.sh`, `.js`, `.ts`, `.jl`), with header opt-out comment support | `path`, `paths-ignore`, `extensions`, `opt-out-comment`, `fail`, `python-version` |
| `check-phi.yml` | Scan PRs (added lines only) for content that looks like PHI -- SSNs, medical record numbers, dates of birth, study/participant identifier literals, PHI column headers in data files | `detectors`, `paths-ignore`, `allowlist-file`, `fail` |
| `check-secrets.yml` | Scan the repository's git **history** for committed credentials (API tokens, private keys, high-entropy password assignments) with gitleaks | `version`, `checksums-sha256`, `config`, `paths-ignore`, `allowlist-file`, `log-opts`, `push-scope-pushed-commits`, `fail`, `timeout-minutes` |
| `check-source-overlap.yml` | Flag Markdown and Quarto paragraphs that copy a reference text (word 6-gram overlap against PDFs in a private corpus repository), as a guard against unintentional plagiarism | `corpus-repo`, `corpus-files`, `base-ref`, `paths`, `paths-ignore`, `min-run`, `fail`; secret `corpus-token` |
| `check-repo-hygiene.yml` | Standard repository hygiene check suite (junk files, secrets, non-standard characters, new line breaks, typos, YAML lint, workflow lint, Markdown lint) | `fail`, `warn-only`, `check-junk-files`, `check-secrets`, `check-non-standard-chars`, `check-new-line-breaks`, `check-typos`, `lint-yaml`, `lint-workflows`, `lint-markdown` |
| `check-quarto-website.yml` | Standard check suite for Quarto website repositories: repository hygiene, AI tells, QMD prose linting, lychee link checking, links to missing Quarto pages, and bibliography DOIs; new line breaks, orphaned images, typed code output, and informal definitions in prose are off by default, since `content-checks.yml` runs them | `fail`, `warn-only`, `check-junk-files`, `check-secrets`, `check-non-standard-chars`, `check-new-line-breaks`, `check-typos`, `check-ai-tells`, `lint-yaml`, `lint-workflows`, `lint-markdown`, `lint-qmd`, `check-links`, `check-quarto-links`, `check-orphaned-images`, `check-typed-output`, `check-informal-definitions`, `check-bibliography-dois` |
| `check-quarto-book.yml` | Standard check suite for Quarto book repositories: repository hygiene, AI tells, QMD prose linting, link checking across chapters, links to missing Quarto pages, orphaned images, typed code output, informal definitions in prose, bibliography DOIs, and equation renders | `fail`, `warn-only`, `check-junk-files`, `check-secrets`, `check-non-standard-chars`, `check-new-line-breaks`, `check-typos`, `check-ai-tells`, `lint-yaml`, `lint-workflows`, `lint-markdown`, `lint-qmd`, `check-links`, `check-quarto-links`, `check-orphaned-images`, `check-typed-output`, `check-informal-definitions`, `check-bibliography-dois`, `check-equation-renders` |
| `check-quarto-manuscript.yml` | Standard check suite for Quarto manuscript repositories: repository hygiene, AI tells, QMD prose linting, link checking across manuscript sections, links to missing Quarto pages, orphaned images, typed code output, informal definitions in prose, bibliography DOIs, and equation renders | `fail`, `warn-only`, `check-junk-files`, `check-secrets`, `check-non-standard-chars`, `check-new-line-breaks`, `check-typos`, `check-ai-tells`, `lint-yaml`, `lint-workflows`, `lint-markdown`, `lint-qmd`, `check-links`, `check-quarto-links`, `check-orphaned-images`, `check-typed-output`, `check-informal-definitions`, `check-bibliography-dois`, `check-equation-renders` |
| `check-r-package.yml` | Standard check suite for R package repositories: repository hygiene, AI tells, duplicate roxygen docs, one function per file, and Air formatting | `fail`, `warn-only`, `check-junk-files`, `check-secrets`, `check-non-standard-chars`, `check-new-line-breaks`, `check-typos`, `check-ai-tells`, `lint-yaml`, `lint-workflows`, `lint-markdown`, `check-duplicate-roxygen`, `check-one-function-per-file`, `check-formatting` |
| `check-python-package.yml` | Standard check suite for Python package repositories: repository hygiene, Ruff linting and formatting, and pytest execution | `fail`, `warn-only`, `python-version`, `check-junk-files`, `check-secrets`, `check-non-standard-chars`, `check-new-line-breaks`, `check-typos`, `lint-yaml`, `lint-workflows`, `lint-markdown`, `check-ruff`, `check-formatting`, `check-tests` |
| `student-qmd.yml` | Write a self-contained student `.qmd` per assessment source whose answers sit in `.sol` divs (includes inlined; answer-key-only divs and comments removed), check each against its source with Pandoc, and render each alone in an empty directory | `sources`, `working-directory`, `output-dir`, `hidden-classes`, `answer-profiles`, `student-profile`, `drop-render-chunks`, `prune-macros`, `drop-front-matter-keys`, `require-answers`, `check`, `render`, `render-to`, `index-title`, `index-back-href`, `checkout-submodules`, `artifact-name` |
| `check-links.yml` | lychee link check with bundled config, PR skip-label, and auto-issue on `main` | `lychee-config`, `lychee-args`, `fail`, `fail-if-empty`, `create-issue-on-main`, `skip-label`, `fail-on-any-5xx` |
| `check-quarto-links.yml` | Fail on relative links from `.qmd`/`.md`/`.Rmd` sources to pages that do not exist, which Quarto only warns about (`Unable to resolve link target`) and lychee does not read out of a `.qmd`, and on includes of a file that git does not hold; source level, include-aware, no render; optional `check-fragments` also verifies each link's `#anchor`, and `site-urls` the anchors of absolute links into sibling sites | `globs`, `target-extensions`, `paths-ignore`, `fail`, `check-fragments`, `partial-globs`, `external-targets`, `site-urls` |
| `check-orphaned-images.yml` | Report tracked images that no tracked source file references by file name; warn-only by default, optionally limited to the images a PR adds | `paths`, `extensions`, `source-extensions`, `paths-ignore`, `added-only`, `fail` |
| `lint-yaml.yml` | yamllint over tracked YAML with a bundled config, plus a check that flags long `run:` script blocks as decomposition candidates | `python-version`, `config-file`, `paths-ignore`, `fail`, `strict`, `max-script-lines`, `fail-on-long-scripts` |
| `lint-markdown.yml` | markdownlint-cli2 over tracked Markdown with a bundled config, plus checks for long fenced code blocks, list-item merge splices, and blank lines that split a table | `config-file`, `globs`, `paths-ignore`, `fail`, `max-code-block-lines`, `fail-on-long-code-blocks`, `base-ref`, `fail-on-item-splices`, `fail-on-table-splits` |
| `check-new-line-breaks.yml` | Diff-scoped check that flags newly-added Markdown lines packing more than one sentence/clause onto one source line | `python-version`, `globs`, `paths-ignore`, `fail`, `clause-breaks`, `clause-min-length`, `table-cells`, `clause-markers`, `clause-marker-min-before` |
| `check-typed-output.yml` | Flag typed ("faked") code output in `.qmd` files -- a `# ->` / `#>` / `# Output:` comment standing in for a printed value inside a code fence, or a hand-written output block right after one -- whole-tree or diff-scoped, warn-only by default | `python-version`, `patterns`, `globs`, `paths-ignore`, `fail`, `diff-scoped` |
| `check-quarto-prose.yml` | Diff-scoped, blocking prose check over `.qmd` and `.md` files: a notes div that holds an example, remark or definition, and a phrase from a list of idioms, cliches and slang (bundled or your own); code, math, comments and most front matter are not scanned | `globs`, `paths-ignore`, `base-ref`, `idioms-file`, `allow-file`, `fail` |
| `check-informal-definitions.yml` | Flag technical concepts defined in running prose rather than inside formal Quarto definition divs (`::: {#def-...}`) -- whole-tree or diff-scoped | `globs`, `paths-ignore`, `fail`, `diff-scoped`, `base-ref` |
| `check-literal-math-letters.yml` | Diff-scoped, warn-only check that flags literal Latin and Greek letters in math (a bare `y`, `\theta`) where a semantic macro from Morrison-Lab/macros belongs | `globs`, `paths-ignore`, `fail`, `whole-tree`, `mode`, `letters`, `wrappers`, `macros-file`, `operators`, `roles` |
| `check-wikipedia-further-reading.yml` | Diff-scoped, blocking check that flags a Wikipedia citation or link in a Further reading list item (Wikipedia pages are citations only) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-redundant-citations.yml` | Diff-scoped, warn-only check that flags a source cited twice, with the same locator, in one div or passage (cite a source once per div) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-self-credits.yml` | Diff-scoped, warn-only check that flags a formal credit to the group's own work (a citation of an own bibliography entry, or a credit phrase beside an own site or name) | `config`, `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-pr-concerns.yml` | Diff-scoped, blocking check that fails a PR changing both content paths and infrastructure paths; content and infrastructure go in separate PRs, and the `mixed-ok` label lifts it ([#1188](https://github.com/Morrison-Lab/gha/issues/1188)). | `content-paths`, `infra-paths`, `paths-ignore`, `exempt-label`, `fail` |
| `cancel-superseded.yml` | Cancels queued and running runs of a PR started for an old head or before the PR closed ([#1400](https://github.com/Morrison-Lab/gha/issues/1400)). | `runs-on` |
| `check-def-commentary.yml` | Diff-scoped, blocking check that flags commentary written inside a `#def-` div ("It is not", "Note that", "Unlike" and similar) when a PR adds the line; a definition holds the definition, its notation and its display equation only, and commentary goes in a `#rem-` div ([#1180](https://github.com/Morrison-Lab/gha/issues/1180)). It also flags a note, warning, caution or important callout nested inside a definition, result or example div ([ai-config#7482](https://github.com/Morrison-Lab/ai-config/issues/7482)). `<!-- check-def-commentary: allow -->` exempts a line, or the callout on the next line | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-unexplained-contrasts.yml` | Diff-scoped check that flags a contrast ("X, not Y", "does not mean", "rather than a") in a `#def-`, `#rem-` or `#note-` div that cites no source; a kept contrast must say who holds the other reading, with a source ([#1302](https://github.com/Morrison-Lab/gha/issues/1302)). `<!-- check-unexplained-contrasts: allow -->` exempts a line | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-unexplained-choices.yml` | Diff-scoped check that fails when a binning choice in code (`cut()`, `breaks=`, `bins=`, `binwidth=`) sits in a figure, example or section whose prose gives no reason for it ([ai-config#4905](https://github.com/Morrison-Lab/ai-config/issues/4905)). `<!-- check-unexplained-choices: allow -->` exempts a line | `globs`, `paths-ignore`, `fail`, `model-settings`, `whole-tree` |
| `check-exercise-before-result.yml` | Diff-scoped, blocking check that flags a `#thm-`, `#lem-`, `#cor-` or `#prp-` div added or edited without an exercise and its solution just before it in the chapter's include order ([#1242](https://github.com/Morrison-Lab/gha/issues/1242)), and an exercise that asks for a result the chapter has already stated ([#1996](https://github.com/Morrison-Lab/gha/issues/1996)). `<!-- check-exercise-before-result: allow -->` exempts a result or an exercise | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-solution-citations.yml` | Diff-scoped, blocking check that flags a citation of a solution (`@sol-`) or of a bare exercise (`@exr-`, [#1314](https://github.com/Morrison-Lab/gha/issues/1314)) inside a `proof` div or a `#thm-`, `#lem-`, `#cor-` or `#prp-` div when a PR adds the line; a derivation cites a result div that follows the solution, not the solution itself ([#1234](https://github.com/Morrison-Lab/gha/issues/1234)). A one-line proof that only cites one solution is allowed ([#1251](https://github.com/Morrison-Lab/gha/issues/1251)). `<!-- check-solution-citations: allow -->`, or a sentence reading "the solution (or answer) to @exr-slug", exempts a line whose exercise asks students to prove the result (the sentence excuses only that exercise and `@sol-slug`) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-caller-permissions.yml` | Whole-tree, blocking check that fails when a workflow calls a `Morrison-Lab/gha` reusable workflow from a job that does not grant the permissions the callee's jobs request, which GitHub rejects at startup with no log (Morrison-Lab/lds#1468), when a public repository's job names a self-hosted runner, or when a `report-main-failure.yml` caller's workflow list leaves out a workflow that runs on `main` | `workflows-dir`, `fail` |
| `check-exm-figures.yml` | Diff-scoped, blocking check that flags an example div (`#exm-`) with no figure, when a PR adds a line to it; `<!-- no-figure: reason -->` exempts one ([#1193](https://github.com/Morrison-Lab/gha/issues/1193)) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-lab-exposition.yml` | Diff-scoped, blocking check that flags a definition, result, or remark div (`#def-`, `#thm-`, `#lem-`, `#prp-`, `#cor-`, `#cnj-`, `#rem-`) that a PR adds to a lab page or to a file a lab page includes, and an added include of one; `<!-- lab-exposition-ok: reason -->` exempts one (psw "Keep expository content out of labs") | `pages`, `prefixes`, `paths-ignore`, `fail`, `whole-tree` |
| `check-lab-method.yml` | Diff-scoped, warn-only check that flags a lab section whose exercises never use the method its heading names: no `exr-` div in the section holds a word that starts like one of the heading's content words; `<!-- lab-method-ok: reason -->` exempts one section (psw "Write labs for both languages and any computer") | `pages`, `prefixes`, `stopwords`, `terms`, `paths-ignore`, `fail`, `whole-tree` |
| `check-contour-3d.yml` | Diff-scoped, warn-only check that flags a contour or level-curve plot with no 3D surface plot of the same function, or with one in a separate figure, when a PR adds a line to it; `<!-- no-3d: reason -->` exempts one ([#1443](https://github.com/Morrison-Lab/gha/issues/1443), [#1999](https://github.com/Morrison-Lab/gha/issues/1999)). Also fails a plotly 3D scene that sets no `aspectmode`; `<!-- aspectmode-ok: reason -->` exempts a file ([#1993](https://github.com/Morrison-Lab/gha/issues/1993)) | `globs`, `paths-ignore`, `fail`, `require-paired`, `aspect-fail`, `whole-tree` |
| `check-static-figures.yml` | Diff-scoped, warn-only check that flags an interactive figure that runs only in HTML output with no static version in its file, and a note that sends readers to the HTML version instead of showing the figure, when a PR adds the note or a line to that figure's chunk; `<!-- static-version: reason -->` exempts a file ([#1822](https://github.com/Morrison-Lab/gha/issues/1822)) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-function-graphs.yml` | Diff-scoped, warn-only check that flags a definition div (`#def-`) of a function of one or two inputs when no example after it graphs a specific instance, when a PR adds a line to the div; `<!-- no-graph: reason -->` exempts one ([#1838](https://github.com/Morrison-Lab/gha/issues/1838)) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-tautological-equations.yml` | Diff-scoped, blocking check that expands the shared macros on each side of an `=`, `:=`, `\coloneqq`, `\eqdef` or other equality in `$...$` and `$$...$$` math, and fails when both sides render identically, such as `\bform{\matr{A}}{\vx}{\vy} \eqdef \tp{\vx} \matr{A} \vy`, or when two different macros in one equation print the same symbol, such as `\Noise` and `\noise` | `macros-file`, `globs`, `paths-ignore`, `submodules`, `submodule-paths`, `fail`, `whole-tree` |
| `check-double-transposes.yml` | Diff-scoped, blocking check that expands the shared transpose macros (`\tp`, `\pt`) in `$...$` and `$$...$$` math, and fails on a transpose applied to something that already ends in one, such as `\tp{\vdesign\pt{\vx_1}}` or `x^{\top\top}` | `macros-file`, `globs`, `paths-ignore`, `submodules`, `submodule-paths`, `fail`, `whole-tree` |
| `check-ball-neighborhoods.yml` | Diff-scoped check that flags a neighborhood written as a norm inequality, such as `\norm{\vx - \vx^*} < \delta`, where the notation rule asks for membership in a ball, `\vx \in \ball{\vx^*}{\delta}` | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-index-parens.yml` | Diff-scoped check that flags an observation index written in parentheses, such as `y_{(i)}` or `\hat{y}(i)`, where the notation rule asks for a plain subscript, `y_i`, and keeps parentheses for a function's input | `indices`, `symbols`, `functions`, `macros-file`, `submodules`, `submodule-paths`, `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-bare-mid.yml` | Diff-scoped check that flags a bare `\mid` in math and suggests `\condE`, `\condVar`, `\condCov`, `\condPr`, `\condpmf`, `\condpdf`, `\condcdf`, `\given`, `\setbuild` or `\divides` | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-recall-links.yml` | Diff-scoped check that fails a recall div (`::: {.recall}`) that links to no definition (`@def-x`, `@site:def-x`, or a link to `#def-`) | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-undefined-notation.yml` | Diff-scoped check that flags notation used in math (a form from `forms.csv`, such as `\Pr(X \in dx)`) when no definition, notation div or notation sentence in the repository introduces it | `globs`, `paths-ignore`, `forms-file`, `notation-files`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-mixed-macro-forms.yml` | Diff-scoped check that flags a div or passage writing one quantity in two forms, such as the average fit as both `\avgfitf` and `\Epredvalf`, from the macros library's `data/equivalent-forms.csv` | `forms-file`, `globs`, `paths-ignore`, `submodules`, `submodule-paths`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-prose-symbols.yml` | Diff-scoped check that warns when a definition or result div names a quantity in prose (the prediction, the fitted model, the variance) with no symbol beside it | `globs`, `paths-ignore`, `prefixes`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-number-sets.yml` | Diff-scoped check that flags the natural numbers in math, such as `\mathbb{N}` or `\Nat_0`, and the integers with a `+` script, such as `\mathbb{Z}^+`, which sources disagree on whether to start at 0, and a spelled-out `\mathbb{Z}_{\geq 0}`, and suggests `\nonnegints` or `\posints` | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-raw-operatorname.yml` | Diff-scoped check that flags an operator name typed by hand in math, such as `\operatorname{len}`, `\text{Var}`, or `\mathbb{E}`, and asks for the macro from the macros library instead, such as `\len` | `globs`, `paths-ignore`, `macros-file`, `submodules`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-coef-subscripts.yml` | Diff-scoped check that flags a coefficient with a number for its subscript when its covariate has a letter for a name, such as `\hcoef{1} w`, and asks for `\hcoef{w} w` | `macros`, `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-cdf-steps.yml` | Diff-scoped, warn-only check that flags the CDF or quantile function of a discrete distribution when its plot has vertical connectors: `stat_ecdf()`, or `geom_step()` and its relatives in a chunk that names a CDF. A survival curve or another step plot passes | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-cross-site-links.yml` | Diff-scoped check that flags a link to a label on another lab site that uses the full address, and suggests the short form the `cross-site-xrefs.lua` filter reads, such as `[function](@mcs:def-function)`, and a short link whose label the other site does not have; warns by default | `globs`, `paths-ignore`, `index-url`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-citation-authors.yml` | Diff-scoped, warn-only check that flags an author's surname typed next to a citation of the same source, such as `James et al. [@james2021islr, Figure 6.7]` (write `@james2021islr [Figure 6.7]`), when the key starts with the surname | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-swallowed-citations.yml` | Diff-scoped, blocking check that flags an in-text cross-reference followed by a citation bracket, such as `@eq-x [@key, section 3]`, which Pandoc reads as one citation, so `@key` drops out of the page | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-link-citations.yml` | Diff-scoped, blocking check that flags a sentence that ends in a link in parentheses, such as `([a tutorial](https://ubuntu.com/...)).`, in a repository that keeps a bibliography, where the source belongs as `[@key]` | `globs`, `paths-ignore`, `skip-hosts`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-citation-locators.yml` | Diff-scoped, blocking check that flags a citation locator that "and" or "&" cuts in two, such as `[@key, Sections 1.1 and 4.1]`, which prints as "[4, Sec. 1.1] and 4.1" with the tail outside the citation, and, with `whole-locator`, any other locator Pandoc does not read whole, such as `[@key, Appendix B]`; with `web-parts`, also warns about a web link that opens the top of a page when its sentence names one section of it | `globs`, `paths-ignore`, `fail`, `whole-locator`, `web-parts`, `whole-tree`, `python-version`, `runs-on` |
| `check-page-figures.yml` | Diff-scoped, warn-only check that flags a notes page, read with its includes expanded, that holds at least three definitions and examples and no figure ([#2477](https://github.com/Morrison-Lab/gha/issues/2477)) | `globs`, `paths-ignore`, `min-divs`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-legend-position.yml` | Diff-scoped, blocking check that flags a legend placed beside or above its plot in ggplot2, matplotlib, plotly, or Observable Plot code, since a legend below keeps the figure's width on a phone ([#2342](https://github.com/Morrison-Lab/gha/issues/2342)) | `globs`, `paths-ignore`, `implicit`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-simulated-data.yml` | Diff-scoped, warn-only check that flags an example or exercise whose code builds its dataset from random draws, since a real dataset teaches more outside a simulation study ([#2025](https://github.com/Morrison-Lab/gha/issues/2025)) | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-nested-python-calls.yml` | Diff-scoped, blocking check that flags a function call passed straight to another call (`f(g(x))`) in the Python chunks of `.qmd` files; a method chain and the argument of `print()` pass ([#2434](https://github.com/Morrison-Lab/gha/issues/2434)) | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-table-captions.yml` | Diff-scoped, failing-by-default check that flags a pipe table, a grid table, or a chunk that prints a table when it has no `#tbl-` label and caption | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-example-placement.yml` | Diff-scoped, warn-only check that flags a definition or result with no example after it, a definition that only an exercise follows, an example placed after a later definition than the one it links to, one example whose title joins two definitions, an example left behind when the definition or result before it moves, and a new example that follows none | `globs`, `paths-ignore`, `rules`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-list-markers.yml` | Diff-scoped, blocking check that flags a wrapped line of a list item that opens with a lettered or roman marker, such as `(C)`, which Pandoc reads as the start of a new list and renumbers, or a line of a list item or at the start of a block that opens with a cross-reference such as `(@sec-foo)`, which Pandoc reads as a numbered example's marker | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-chunk-options.yml` | Diff-scoped, blocking check that flags a chunk option line (`#\| fig-height: 3`) below the option block at the top of its chunk, which knitr and Quarto read as a comment and drop with no warning | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-ojs-blocks.yml` | Diff-scoped, blocking check that flags an unnamed OJS block cell that returns no value, so the page prints `undefined` | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-python-requires.yml` | Diff-scoped, blocking check that flags an import in a `{python}` chunk when no R code of its page names the package, so the build stops with `ModuleNotFoundError` | `globs`, `paths-ignore`, `provided`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-notes-name-links.yml` | Diff-scoped, warn-only check that flags the name of a course's notes, such as "the CSCI 481 notes", that is not a link | `globs`, `paths-ignore`, `sites`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-crossref-targets.yml` | Warn-only check (blocking with `fail`) that flags a Quarto crossref, such as `@exr-squares`, whose id nothing defines, so the render prints `?@exr-squares`, a link such as `[squares](#exr-squares)`, which goes nowhere, and a crossref inside a formula, which the page prints as written unless the document loads qwx's `math-xrefs.lua` filter; `document` scope requires the id in the same document or a file it includes, and `site` scope requires it in any page. Reports what the merge base lacks | `scope`, `globs`, `paths-ignore`, `prefixes`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-quoted-titles.yml` | Blocking check (warn-only with `fail: false`) that flags a quoted string citing a titled div or section by its title, such as "Squares: the sum" for an exercise, where a crossref such as `@exr-squares` belongs; titles come from every page, and one shorter than `min-words` is not matched. Reports what the merge base lacks | `globs`, `paths-ignore`, `prefixes`, `min-words`, `group-separator`, `cue-words`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-citation-placement.yml` | Diff-scoped, blocking check that flags a citation placed right after a bold or italic term in a definition div while the sentence goes on, such as `A **unit vector** [@key] is a vector ...`, so the citation splits the defined phrase; move it to the end of the claim ([#2346](https://github.com/Morrison-Lab/gha/issues/2346)) | `globs`, `paths-ignore`, `prefixes`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-duplicate-definitions.yml` | Diff-scoped, blocking check that flags a definition or result div a PR adds or edits when another div in the repository has its id or one of its names (title, aliases, bold terms), or when an earlier site named in `sites` publishes the id or name in its `anchor-index.json`; link the existing definition ([#1994](https://github.com/Morrison-Lab/gha/issues/1994)). Matches with `warn-sites` only warn, and `<!-- local-definition-ok: reason -->` exempts one | `sites`, `warn-sites`, `globs`, `paths-ignore`, `prefixes`, `id-prefixes`, `index-url`, `fail`, `whole-tree` |
| `check-tree-lists.yml` | Diff-scoped, blocking check that flags a definition, example, theorem-type, remark or exercise div that mentions a tree, holds a list nested three or more levels deep and has no figure, when a PR adds a line to it; draw the tree as a diagram figure ([#1263](https://github.com/Morrison-Lab/gha/issues/1263)). `<!-- no-tree-figure: reason -->` exempts one | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-outtakes-duplicates.yml` | Diff-scoped, blocking check that flags a paragraph a PR adds to a live page that is also in an outtakes file, or adds to an outtakes file while it is still on a live page; delete the other copy ([#2445](https://github.com/Morrison-Lab/gha/issues/2445)). `<!-- outtakes-duplicate-ok: reason -->` exempts one | `globs`, `paths-ignore`, `outtakes`, `min-words`, `min-run`, `density`, `fail`, `whole-tree` |
| `check-nav-sync.yml` | Blocking check that flags a Quarto website whose navbar menus and sidebar sections list different pages, in a different order, or under different module names ([#2398](https://github.com/Morrison-Lab/gha/issues/2398)). Reads the config file whole. | `config`, `ignore`, `fail`, `python-version`, `runs-on` |
| `check-errata-label.yml` | Diff-scoped, blocking check for a site with a Corrections page: a PR that edits a published page carries the `errata` label and an `Errata:` line in its description, or says `Errata: none` with a reason ([#2527](https://github.com/Morrison-Lab/gha/issues/2527)). | `label`, `content-paths`, `paths-ignore`, `fail`, `python-version`, `runs-on` |
| `check-search-shortcut.yml` | Blocking check that flags a Quarto site whose search opens on Ctrl/Cmd-F or Ctrl/Cmd-S: a `_quarto*.yml` project that defines a `website:` or `book:` and sets no `keyboard-shortcut`, or any `keyboard-shortcut` that lists more than `"/"` ([#1287](https://github.com/Morrison-Lab/gha/issues/1287)). Reads the config files whole; `search: false` turns the site search off | `globs`, `paths-ignore`, `fail` |
| `check-template-identity.yml` | Blocking check for a template repository: [fails a repository made from the template](https://github.com/Morrison-Lab/gha/issues/2154) while its config files still hold the template's repository URL (`github.com/<owner>/<name>`), Pages URL (`<owner>.github.io/<name>`), or a listed literal such as the template's title, or while `site-url` or `repo-url` names another repository. Passes with a notice in the template itself; reads the named files whole | `template`, `files`, `strings`, `fail` |
| `check-generated-files.yml` | Blocking check for a repository that commits generated files: runs the caller's generator and [fails when a committed generated file no longer matches its source](https://github.com/Morrison-Lab/ai-config/issues/6610), naming each stale file (read-only) | `command`, `setup`, `paths`, `submodules`, `fail` |
| `test-tools.yml` | Runs a repository's self-tests for its own scripts and Lua filters: every file that matches `tests`, all of them even when one fails, and an error when a glob matches no file (read-only) | `tests`, `packages`, `quarto` |
| `check-lone-subfloats.yml` | Diff-scoped, blocking check that flags a figure or table whose reader sees [one subfigure or subtable](https://github.com/Morrison-Lab/gha/issues/2173): a float with one subfloat, subfloats one per tab of a tabset (a language tabset whose chunks keep their `fig-` labels), or a chunk with a one-entry `fig-subcap`; `<!-- check-lone-subfloats: allow: reason -->` exempts one | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-stub-sections.yml` | Diff-scoped, blocking check that flags a [stub section](https://github.com/Morrison-Lab/psw/pull/810): a heading whose short body only says, sentence by sentence, that its content moved to or is on another page; redirect its old ids to the new page, then delete the stub; `<!-- check-stub-sections: allow: reason -->` exempts one | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-bitmap-figures.yml` | Diff-scoped, blocking check that flags a new bitmap figure where a script-generated vector graph would do (Morrison-Lab/lds#3086): a new `.png`/`.jpg`/`.gif`/`.bmp`/`.tif`/`.webp` file, a new image reference to one, or a new raster figure device (`fig-format: png`, `dev: png`, a `ggsave()` or `savefig()` writing a bitmap); `paths-ignore` allows a screenshot directory and `<!-- check-bitmap-figures: allow: reason -->` exempts a line | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-equation-labels.yml` | Diff-scoped, blocking check that flags a `$$ ... $$` display equation with no `{#eq-...}` label, since only a labeled equation gets a number and an anchor (moved from [Morrison-Lab/ids#201](https://github.com/Morrison-Lab/ids/pull/201)); `<!-- check-equation-labels: allow: reason -->` exempts one | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-figure-alt-text.yml` | Diff-scoped, blocking check that flags a figure or image with no text alternative (WCAG 2.1 SC 1.1.1): a Markdown image with empty alt text and no `fig-alt`, an `<img>` with no `alt`, or a figure chunk (label `fig-...` or a `fig-cap`) with no `fig-alt` ([gha#2510](https://github.com/Morrison-Lab/gha/issues/2510)); `<!-- check-figure-alt-text: allow: reason -->` exempts one | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-figure-keys.yml` | Diff-scoped, warn-only check that flags a Mermaid flowchart whose styles carry meaning with no key: dashed links beside solid ones, thick links or borders, nodes in different colors, or bold labels on some nodes, when neither the chunk's `fig-cap`, its `#fig-` div, nor the 3 lines of text before it name the style ([gha#2568](https://github.com/Morrison-Lab/gha/issues/2568)); `<!-- check-figure-keys: allow: reason -->` exempts one | `globs`, `paths-ignore`, `fail` (default `false`), `whole-tree` |
| `check-silent-chunks.yml` | Diff-scoped, warn-only check that flags [an R or Python code chunk readers can see but that shows no figure, table, or output](https://github.com/Morrison-Lab/ai-config/issues/4280), such as one that only assigns; `<!-- check-silent-chunks: allow: reason -->` before the chunk exempts one. Unless `adjacent-chunks` is off, also flags neighboring chunks that split one step, or that show two languages outside a tabset | `globs`, `paths-ignore`, `adjacent-chunks`, `fail` (default `false`), `whole-tree` |
| `check-step-reasons.yml` | Diff-scoped, warn-only check that flags a step of a displayed derivation (three or more chained relations) with no reason beside it, and a derivation introduced as starting from a definition whose first step names none, and a "by definition" that names no definition ([#2923](https://github.com/Morrison-Lab/gha/issues/2923)); `<!-- check-step-reasons: allow: reason -->` before the display exempts it | `globs`, `paths-ignore`, `fail` (default `false`), `whole-tree` |
| `check-one-repo-only.yml` | Diff-scoped, blocking check that flags a rule, check, filter, action, or workflow that a pull request puts in one repository only, and an edit to one site's copy of a shared file ([ai-config#7498](https://github.com/Morrison-Lab/ai-config/issues/7498)); `repo-only: <why>` exempts a rule or a new file. | `paths-ignore`, `fail`, `python-version`, `runs-on` |
| `check-page-prefixed-links.yml` | Diff-scoped, blocking check that flags an added link naming a page of the site in front of an id, `[risk](big-ideas.qmd#def-risk)`, on a site whose filters (`Morrison-Lab/qwx` or `site-xrefs.lua`) find the page ([ai-config#7498](https://github.com/Morrison-Lab/ai-config/issues/7498)); `<!-- check-page-prefixed-links: allow: reason -->` exempts a line. | `globs`, `paths-ignore`, `whole-tree`, `fail`, `python-version`, `runs-on` |
| `check-stranded-transitions.yml` | Diff-scoped, warn-only check that flags an unchanged line opening with a word such as "For example" or "So" when the diff replaced the passage just before it ([#2929](https://github.com/Morrison-Lab/gha/issues/2929)); `<!-- check-stranded-transitions: allow: reason -->` on the line exempts it | `globs`, `paths-ignore`, `fail` (default `false`) |
| `check-forward-crossrefs.yml` | Diff-scoped check, warn-only by default, that flags a use of content the reader has not reached yet in sidebar reading order: an exercise, example, solution, definition, or result div citing a label defined further down its page, outside that div; an `@id` citation of, or link to, a label first defined on a later page, and a plain mention of a term defined later ([gha#2453](https://github.com/Morrison-Lab/gha/issues/2453)); also flags a link to another lab site's label below this page's own definition with the same id ([gha#3034](https://github.com/Morrison-Lab/gha/issues/3034)); `<!-- check-forward-crossrefs: allow: reason -->` exempts one | `config`, `div-prefixes`, `mentions`, `mention-min-words`, `prior-repos`, `later-sites`, `paths-ignore`, `fail`, `whole-tree`, `submodules`, `submodule-paths` |
| `check-submodule-includes.yml` | Diff-scoped, blocking check that flags an `include` shortcode whose path resolves into a git submodule other than `latex-macros`, since notes sites link to each other's content rather than include it ([#2404](https://github.com/Morrison-Lab/gha/issues/2404)); `<!-- check-submodule-includes: allow: reason -->` exempts one | `globs`, `paths-ignore`, `allow-submodules`, `fail`, `orphans`, `whole-tree` |
| `check-orphaned-submodules.yml` | Whole-tree, blocking check that fails when the repository tracks a submodule whose path has no entry with a `url` in `.gitmodules`, which stops every checkout with submodules ([#2671](https://github.com/Morrison-Lab/gha/issues/2671)). | `fail` |
| `check-csv-width.yml` | Diff-scoped, blocking check that reads each CSV file a PR changes and flags a row whose field count differs from the header's, such as a row with an unquoted comma ([#1801](https://github.com/Morrison-Lab/gha/issues/1801)) | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-sources-record.yml` | Diff-scoped, blocking check that fails a PR adding a new notes page (default `chapters/*.qmd`, not a `_` subfile) when `data/sources.csv` has no row naming it in `covers`, so each new page carries its open-materials survey ([#2509](https://github.com/Morrison-Lab/gha/issues/2509)); a page split off from existing pages is not new; it also validates the record's header, `kind`, and `outcome`, and `<!-- check-sources-record: allow: reason -->` exempts a page | `pages`, `sources-file`, `paths-ignore`, `fail`, `whole-tree` |
| `check-answer-space.yml` | Whole-render, blocking check that renders the student copy and answer key to PDF and fails an exam question with less room to write than `min-space`, or less than `ratio` times its answer's length in the key; it reads the PDFs because LaTeX drops a vertical space at a page break ([#2266](https://github.com/Morrison-Lab/gha/issues/2266)) | `student-render`, `key-render`, `files`, `min-space`, `ratio`, `fail` |
| `check-derivations.yml` | Whole-tree, blocking check that reads each `*.derivations.yml` sidecar and checks, with SymPy, that every step of the displayed derivations it names follows from the line before by the rules its justification names, and that every line is true under a simulated regression model (moved from Morrison-Lab/lds#3523) | `dirs`, `notation`, `fail` |
| `content-checks.yml` | One job that runs every diff-scoped content check in this repository, found from their `action.yml` files, so a check merged here runs in each caller after the next tag slide with no new caller workflow; a `.github/content-checks.yml` in the caller turns checks off and sets their inputs (gha#1848) | `config`, `only`, `whole-tree`, `submodules` |
| `check-visualization-figures.yml` | Diff-scoped, blocking check that flags a div that asks for a picture (visualize, plot, sketch, draw, contour, picture, diagram, or mark points on a surface, in an exercise or example title or an exercise prompt, or visualize in any title) but has no figure, when a PR adds a line to it; an exercise's figure may be in its solution; `<!-- no-figure: reason -->` exempts one | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-geometric-figures.yml` | Diff-scoped, blocking check that flags a geometric claim (contour, ellipse, circle, level set, tangent, hyperplane, decision boundary, ...) with no figure within `window` lines or in an enclosing div, when a PR adds the line; `<!-- no-figure: reason -->` exempts one; a geometric term's definition (curve, plane, distance, margin, ...) whose next example has no figure is flagged too, and with `definitions: new` every definition the PR adds is, or with `definitions: all` every one it touches | `window`, `definitions`, `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-self-contained-captions.yml` | Diff-scoped, blocking check that flags a figure or table caption whose first sentence only points to another div ("The symmetry of @exm-x."); `<!-- caption-ref: reason -->` exempts one ([#1237](https://github.com/Morrison-Lab/gha/issues/1237)) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-code-messages.yml` | Diff-scoped, failing-by-default check that flags a `geom_smooth()` or `stat_smooth()` call missing `method` or `formula`, and a `geom_histogram()` or `stat_bin()` call with no `bins`, `binwidth` or `breaks`, when a PR adds a line to it, so a render prints no warning or message; it also flags a top-level `_` binding in a `{python}` chunk, which makes later matplotlib calls print their values; the `check-code-messages` action also scans a rendered site (`site-dir`) for Quarto `cell-output-stderr` blocks | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-axis-titles.yml` | Diff-scoped, blocking check that flags [an axis title made only of a symbol or expression](https://github.com/Morrison-Lab/gha/issues/1235) ("x", "f(x)") in ggplot2 `labs()`/`xlab()`/`ylab()`, matplotlib `set_xlabel()`/`set_ylabel()` and plotly, when a PR adds it; name the quantity in plain words, symbol optional; it also flags an R plotly title given as a bare string, which plotly.js 3 and later do not show, and a matplotlib figure whose code [sets no label for an axis](https://github.com/Morrison-Lab/gha/issues/2337); `axis-title-ok: reason` exempts a line | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-python-qmd-chunks.yml` | Diff-scoped check that lints the Python chunk lines a PR adds to `.qmd` files with the lab's Ruff configuration (or the repository's own `ruff.toml`), joining a file's chunks in document order and reporting findings at their `.qmd` lines; fails by default | `config`, `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-one-div-per-subfile.yml` | Diff-scoped, warn-only check that flags a subfile holding more than one top-level div, when a PR adds a line to it (one div per subfile; a proof stays with its claim and a solution with its exercise) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-heading-levels.yml` | Diff-scoped, failing-by-default check that flags a heading that breaks its page's outline when a PR adds the heading line: a skipped level, a page whose first heading is deeper than level 1, or a first heading that repeats the page title (a page's title is not a numbered level, so its body starts at level 1). | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-heading-titles.yml` | Diff-scoped, failing-by-default check that flags a clickbait heading when a PR adds it: a question, or a heading (or a phrase after a colon) starting with who, whom, whose, what, when, where, why, how or which; or a heading that is only a prepositional phrase, such as "From a data table to the design matrix". Also flags a theorem-type div's title that breaks the PDF build, a link in a div's title, an example's title that repeats the label the div already renders ("Numerical example: ..."), and a remark title that joins two topics with ", and" and no earlier comma. Lists each other title that holds the word "and" in the job summary, without failing. | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-result-titles.yml` | Diff-scoped, failing-by-default check that flags the title of a theorem, lemma, proposition, corollary, or conjecture div when a PR adds it and the title is not a declarative sentence stating the result; a customary name may come first, followed by a colon. It also flags a touched result whose statement has no display formula or no sentence in words. | `globs`, `paths-ignore`, `prefixes`, `fail`, `whole-tree` |
| `check-title-references.yml` | Diff-scoped, failing-by-default check that flags a link whose text is the title of the heading, page, or titled exercise, example, remark, or result div it targets, with no content type (section, chapter, page, ...) beside it when a PR adds it (psw#660). | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-self-reference.yml` | Diff-scoped check that flags self-referential prose when a PR adds it, and fails by default: a sentence that starts with "This" or "These", a structural noun and a verb such as shows, establishes or covers, and, anywhere in a sentence, a phrase that narrates a source's materials, such as "open their slides with", or credits a claim to one of the lab's notes sites, such as "as the statistics notes also say". With `page-mentions`, also warns about "The page ..." and "on this page" | `globs`, `paths-ignore`, `fail`, `whole-tree`, `page-mentions` |
| `check-page-length.yml` | Diff-scoped, failing-by-default check that flags a page a PR adds to when the page, with its includes expanded, has more than 600 math expressions or 5000 source lines (proxies for over 5 seconds to finish rendering math, and a scroll bar at its smallest length). | `globs`, `paths-ignore`, `max-math`, `max-lines`, `fail`, `whole-tree` |
| `check-heading-siblings.yml` | Diff-scoped, failing-by-default check that flags a heading a PR adds to a group of more than 7 sibling headings (same level, same parent, includes expanded), so a reader scanning the headings can hold them in mind. Also flags a page whose top level holds a single heading, a lone numbered subheading (a 1.1 with no 1.2), a changed page that runs past 500 words with fewer than two sections or before its first section, and a sidebar section or navbar menu in `_quarto*.yml` with one entry. | `globs`, `paths-ignore`, `max`, `min`, `section-words`, `lone`, `sidebar`, `sidebar-globs`, `fail`, `whole-tree` |
| `check-figure-placement.yml` | Diff-scoped, failing-by-default check that flags a figure a PR adds when no prose on its page, subfiles included, cites it with `@fig-id`, or when it sits after the example or exercise div it belongs inside. | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-div-ids.yml` | Diff-scoped, failing-by-default check that flags a fenced div with a theorem-type class (`.remark`, `.theorem`, ...) but no matching id (`#rem-`, `#thm-`, ...), which would render as a plain block quote | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-multipart-exercises.yml` | Diff-scoped check that fails when a PR adds or revises an exercise div (`#exr-`) holding more than one part (lettered, roman or numbered items, or inline `(a) first, (b) second`); split each part into its own div | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-split-solutions.yml` | Diff-scoped check that fails when a PR touches a split exercise (several `#exr-` divs sharing a slug once `-partK` is removed) whose solution is not split with it: a missing or orphaned `#sol-`, part labels in a solution, or a figure a sibling exercise asks for; a solution whose code reports what only a sibling asks for gets a warning that never blocks | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-restated-results.yml` | Diff-scoped, warn-only heuristic check that flags a derivation solution (`#sol-` whose exercise asks to derive, prove, show or solve and whose solution displays an equation) when a PR edits it and no `#thm-`, `#lem-`, `#cor-` or `#prp-` div restates the result after the exercise | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-results-in-remarks.yml` | Diff-scoped, warn-only heuristic check that flags a remark div (`#rem-`) that a PR edits and that displays an equation and states a claim ("equals", "is at least", "for all", "holds"), or that gives a hypothesis and then a conclusion ("Let ... Then ..."); a result belongs in a `#thm-`, `#lem-`, `#cor-` or `#prp-` div; it also warns about a remark with more than one paragraph ([#2020](https://github.com/Morrison-Lab/gha/issues/2020)) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-result-definition-links.yml` | Diff-scoped, warn-only check that flags a result div (`#thm-`, `#lem-`, `#cor-`, `#prp-`) that a PR edits and that links no definition (an `@def-` cross-reference or a link to a `#def-` anchor) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-corollary-sources.yml` | Diff-scoped, warn-only check that flags a corollary div (`#cor-`) that a PR edits and that names no earlier result (an `@thm-`, `@lem-`, `@cor-`, or `@prp-` cross-reference, or a link to such an anchor) in its statement or its proof | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-definition-expectation.yml` | Diff-scoped, warn-only heuristic check that flags a definition div (`#def-`) that a PR edits and that writes a probability-weighted sum or integral with no expectation operator; define the quantity as an expectation where one fits | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-extracted-lemmas.yml` | Diff-scoped, failing-by-default heuristic check that flags a solution or proof that states a general fact ("for any", "for every" or "for all" before a kind of mathematical object, with math) when a PR edits it and it cites no `#thm-`, `#lem-`, `#cor-` or `#prp-` result | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-definition-equations.yml` | Diff-scoped check that flags a definition div (`#def-`) that a PR edits and that shows more than the equation linking the defined symbol to its definitional expression: a chain of equalities, several display equations, or prose stating an equivalence; equalities and equivalences belong in a result. It also warns about a definition that displays no equation, and about one that says what its term does and never names the category of the term | `globs`, `paths-ignore`, `fail`, `prose-only`, `category`, `whole-tree` |
| `check-hybrid-sentences.yml` | Diff-scoped, failing-by-default heuristic check that flags a sentence in a paragraph a PR edits that states one condition in words and another as a relation between math expressions (a hybrid sentence); write one sentence in words and one displayed in math | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-joined-clauses.yml` | Diff-scoped, warn-only heuristic check that flags a sentence in a paragraph or list item a PR edits that joins two statements with a semicolon; write separate sentences, or a bullet list when the statements are parallel facts | `globs`, `paths-ignore`, `min-words`, `fail`, `whole-tree` |
| `check-back-references.yml` | Diff-scoped, warn-only heuristic check that flags a sentence saying the notes already did something, with no link to the place that did it | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-inline-examples.yml` | Diff-scoped, warn-only heuristic check that flags an example written inline ("for example", "for instance", "as an example", "e.g.") in a definition, result, or remark div a PR edits; an example belongs in its own `#exm-` div with a title | `globs`, `paths-ignore`, `prefixes`, `fail`, `whole-tree` |
| `check-equation-runs.yml` | Diff-scoped, blocking check that flags a sentence listing three or more inline equations one after another (joined only by commas, semicolons, "and", or "or"); they belong in a display, one equation on each row. Also warns about a row of math that chains two or more equals signs | `globs`, `paths-ignore`, `min-equations`, `chains`, `fail`, `whole-tree` |
| `check-hardcoded-values.yml` | Diff-scoped, warn-only check that flags a number typed into the prose of a page whose code could compute it (a decimal with three or more significant digits on a page that runs code, or a number equal to a literal the page's code assigns); it belongs in the prose as inline code | `globs`, `paths-ignore`, `rules`, `min-significant-digits`, `min-integer`, `allow-values`, `fail`, `whole-tree` |
| `check-nested-resource-callouts.yml` | Diff-scoped check that fails a Watch (`.videos`) or Read (`.reading`) callout nested inside a labeled div, such as a definition, example, or remark, where it renders as part of that div; the callout belongs in its own subfile, included after the div. `<!-- check-nested-resource-callouts: allow: reason -->` exempts one. | `globs`, `paths-ignore`, `classes`, `fail` (default `true`), `whole-tree` |
| `check-format-output-files.yml` | Fails when a Quarto page lacks an `output-file` for a format that a per-format publish renders with `quarto render --to FORMAT`, so a deck can no longer overwrite the HTML page | `formats`, `globs`, `paths-ignore`, `fail` |
| `check-rubric-checklists.yml` | Diff-scoped check that warns when a PR adds or revises a grading rubric (`Grading`, `Rubric`, `Marking scheme`, `Mark scheme`) with no task-list item (`- [ ] ...`); most STEM rubrics are checklists | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-single-ask-parts.yml` | Diff-scoped, warn-only check that flags a part of an exercise div (`#exr-`), meaning a list item or paragraph outside its solution, that asks for more than one thing, such as "compute X, and compare it with Y"; each part asks for one thing | `globs`, `paths-ignore`, `python-version`, `fail`, `whole-tree` |
| `check-def-title-synonyms.yml` | Diff-scoped, warn-only check that flags a `#def-` div title listing synonyms with parentheses or "also called" instead of a comma list, primary term first, when a PR adds the title | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-def-wiktionary.yml` | Diff-scoped, warn-only check that flags a `#def-` div whose first bolded defined term has a Wiktionary entry, or else a Wikipedia article, that it does not cite as a `[@key]` citation, whose bold carries a wiki link, or that cites a page that does not exist | `globs`, `paths-ignore`, `bib`, `fail`, `whole-tree` |
| `check-bare-yes-no.yml` | Diff-scoped check that fails when a PR adds a solution paragraph opening with a bare "Yes." or "No." instead of saying what the answer means in the question's terms | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-code-fold.yml` | Diff-scoped check that fails when a PR adds `code-fold: false` to an executed chunk; a chunk is `show` when the prose mentions the code and `true` when it does not; opt in with `require-summary` to also flag a folded chunk with no `code-summary` | `globs`, `paths-ignore`, `fail`, `whole-tree`, `flag-false`, `require-summary`, `default-fold` |
| `check-base-r-tabs.yml` | Diff-scoped check that fails when a PR adds or edits a `panel-tabset` with an "R (tidymodels)" tab and no base R tab; a lab shows tidymodels and base R side by side. With `random-numbers`, also warns about a tabset whose languages draw random numbers that are not synchronized | `globs`, `paths-ignore`, `fail`, `whole-tree`, `random-numbers` |
| `check-serial-comma.yml` | Diff-scoped check that fails when a PR adds a list of three or more items with no comma before the final "and" or "or" | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-exercise-background.yml` | Diff-scoped check, blocking by default, that flags an exercise whose title names a defined term that its body never mentions, when a PR adds a line of the exercise; a body gives the background its title implies | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-exercise-question-paragraph.yml` | Diff-scoped check that fails when a PR adds a paragraph of an exercise that mixes scenario information with the instruction or question; the task goes in its own paragraph | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-exercise-ends-with-task.yml` | Diff-scoped check that fails when a PR adds or edits an exercise whose last block is not a task (a question or an instruction), such as a trailing figure, table, code block or include | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-removed-content.yml` | Diff-scoped check that fails when a PR removes prose sentences that reappear nowhere among its added lines; content is moved, never deleted, and `removed-content-ok: reason` in the PR body opts out. Also fails when a sentence stays but loses a cross-reference link, unless `dropped-crossref-ok: reason` is there ([#2132](https://github.com/Morrison-Lab/gha/issues/2132)), or when a formula leaves a code comment or plot label, unless `dropped-formula-ok: reason` is there ([#2841](https://github.com/Morrison-Lab/gha/issues/2841)), or when an id, a top-level function, or a code file is removed with no new home and the PR body does not name it ([#1211](https://github.com/Morrison-Lab/gha/issues/1211)) | `globs`, `paths-ignore`, `fail`, `pr-body`, `min-overlap`, `crossrefs`, `formulas`, `ids`, `code`, `code-globs` |
| `check-source-credits.yml` | Diff-scoped check that fails when the PR description or a commit message names an outside source (an external URL, or a name after "adapted from" and similar) that no changed page credits; `source-credit-ok: reason` in the PR body opts out | `globs`, `commits`, `ignore-hosts`, `ignore-names`, `fail` |
| `check-key-equations-displayed.yml` | Diff-scoped heuristic check that fails when a PR adds an inline equation in a proof that restates a displayed equation of the theorem or ends a concluding sentence; a key equation goes in display math | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-pr-size.yml` | Diff-scoped, blocking check that fails a PR changing more than 40 files or 1200 lines (added plus deleted); a sweep goes out as minimal batches, generated and lock paths, lines moved unchanged, and the lines of newly added `_fig-*` subfiles are not counted, and the `size-exempt` label lifts the cap ([#1188](https://github.com/Morrison-Lab/gha/issues/1188)). | `max-files`, `max-lines`, `paths-ignore`, `exempt-label`, `fail` |
| `check-note-sheet-rows.yml` | Diff-scoped check, warn-only for the one-concept rules and always blocking for prose and non-table lists, that flags a note-sheet table row holding more than one concept (notation in a label, a label joining two concepts, two formulas in one cell), when a PR adds it | `globs`, `paths-ignore`, `fail`, `whole-tree`, `runs-on` |
| `check-deleted-files.yml` | Blocking check (warn-only with `fail: false`) that fails when a pull request deletes a file `globs` names as kept, such as a question-bank fragment, and the ledger (`DELETED.md` by default) has no row naming its path and the reason; a rename out of `globs` counts as a deletion. Opt-in: with no `globs` it examines nothing | `globs`, `paths-ignore`, `ledger`, `fail`, `python-version`, `runs-on` |
| `check-synced-files.yml` | Diff-scoped, blocking check that fails when a pull request edits or deletes a file that the shared-file sync (`vendor-shared-files`) copied in, and names the source to edit instead; it compares the file with the sha256 in the sync's manifest, so a sync's own pull request passes, and with no manifest it examines nothing | `manifest`, `paths-ignore`, `fail`, `python-version`, `runs-on` |
| `check-definite-antecedents.yml` | Diff-scoped, failing-by-default heuristic that flags a div whose first sentence opens with an unlinked The/These/Those/This/That (psw#291), and a bare demonstrative pronoun (a `this` or `that` standing alone, gha#1460) | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-local-macros.yml` | Diff-scoped, warn-only check that flags LaTeX macros defined outside Morrison-Lab/macros (`\newcommand`, `\def`, `\DeclareMathOperator`), allowing a `macros-override.*` file to redefine only macros the library already has | `globs`, `paths-ignore`, `override-files`, `library`, `submodules`, `fail`, `whole-tree` |
| `check-paired-file-change.yml` | Fail a PR that changes a file matching `trigger-paths` without also changing a file matching `required-paths`, unless the PR carries the skip label (read live from the API) | `trigger-paths`, `required-paths`, `skip-label`, `message` |
| `check-term-links.yml` | Diff-scoped, blocking check that flags a defined technical term whose first use in a div or section is not linked to its definition, and a bold term no definition div covers; the terms come from the corpus's own `#def-` divs and links | `globs`, `paths-ignore`, `terms-file`, `terms-from`, `phrases-from`, `allow-file`, `touched-divs`, `macros`, `fail`, `whole-tree` |
| `annotation-gate.yml` | Fail the run when any other job carries a notice, warning or failure annotation not on an allowlist, so an annotation cannot sit on a green job | `levels`, `allow-patterns`, `job-name` |
| `annotation-gate-run.yml` | Gate a finished run from a `workflow_run` workflow and post the result as an `annotation-gate` check run, for repositories whose checks are spread over many workflow files | `run-id`, `head-sha`, `run-attempt`, `workflow-id`, `all-runs`, `defer-while-running`, `backfill`, `repair-workflows`, `repair-hours`, `levels`, `allow-patterns` |
| `check-fform-paren.yml` | Diff-scoped, warn-only check that flags `\name\paren{...}` (or `\sb{`, `\cb{`) where an f form `\namef{...}` is defined in the macros file (default `latex-macros/macros.qmd`) | `macros-file`, `globs`, `paths-ignore`, `submodules`, `fail`, `whole-tree` |
| `check-iterate-subscripts.yml` | Diff-scoped check that flags an iterate written with a subscript, such as `\vcoef_t` or `\vcoef_{t+1}`, where the notation rule asks for `\iterpoint{\vcoef}{\iter}` | `symbols`, `indices`, `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-precedence-parens.yml` | Diff-scoped check that flags math leaving a logical connective's precedence implicit, such as `x \in A \lor x \in B` (write `(x \in A) \lor (x \in B)`) or `P \land Q \lor R` | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-double-inequalities.yml` | Diff-scoped check that flags a double inequality in math, such as `a < x < b` or `0 \le p \le 1` (write `x \in (a, b)` or `p \in [0, 1]`) | `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-prose-math-relations.yml` | Diff-scoped check that flags a sentence naming a relation its display does not show, such as "proportional to" before an equality (warns by default) | `globs`, `paths-ignore`, `macros-file`, `submodules`, `submodule-paths`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-r-head.yml` | Diff-scoped check that flags an R statement printing a dataset through `head()` (`head(df)`, `df %>% head()`) in a data div: a `_dat-*` subfile or a `#dat-` div, where `df-print` decides how much prints | `data-files`, `globs`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-language-suffix-names.yml` | Diff-scoped check that flags a name ending in a language suffix (`_py`, `_r`, `_jl`) bound in a `{python}`, `{r}`, or `{julia}` chunk, since each language keeps its own namespace | `globs`, `suffixes`, `paths-ignore`, `fail`, `whole-tree`, `python-version`, `runs-on` |
| `check-macro-expansions.yml` | Diff-scoped, warn-only check that flags math that writes out by hand what a shared macro already says, such as `\sum_{i=1}^n` where `\sumin` exists, using the expansions in the macros file (default `latex-macros/macros.qmd`), one expression that uses two macros which print the same symbol, and a complement written as a deviation, `\devof{1}{p}` | `macros-file`, `exclude`, `globs`, `paths-ignore`, `submodules`, `fail`, `whole-tree` |
| `check-dependency-graph.yml` | Run the self-test of a notes repo's vendored `build_dependency_graph.py`, then build its definition and result graph and fail on a cycle | `script-dir`, `pages-dir`, `site`, `fail-on-cycle` |
| `check-write-idiom.yml` | Diff-scoped, failing-by-default check that flags a line opening with `Write the`, `Write a` or `Write an` (after an optional list marker and label), because "Write ..." hides whether to derive, express, state or give | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-avoided-words.yml` | Diff-scoped check (failing by default; a trailing parenthetical link such as `(@def-x)` after a word, and the words "thing" and "things", fail even with `fail: false`) that flags "above"/"below" for a place in the document, "just"/"easy"/"easily", time-relative words such as "currently" and "recently", a generic placeholder set such as "domain A", and back-references such as "the setup of Exercise 1" that name nothing they reuse, "score" for a linear predictor (write "log-odds" or "linear predictor"), British spellings such as "colour" outside code, quotes, titles and links, a denial before its claim ("is not X, it is Y"), and, as warnings only, a function named without the word "function", a function name clipped to a noun such as "the loss", and an optional step not phrased as a condition, per the Google developer documentation style guide | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-proof-statements.yml` | Diff-scoped, failing-by-default check that flags a proof hidden from the slides (`content-hidden` for `revealjs`) or nested inside its theorem div, in a file the PR adds a line to, reasoning words such as "so" and "because" in a theorem statement, and notation for the whole page defined inside a proof | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `check-gradient-lhs.yml` | Diff-scoped, warn-by-default check that flags a stated gradient ("the gradient is ...") whose equation has no gradient symbol on the left | `globs`, `paths-ignore`, `fail`, `whole-tree` |
| `lint-qmd.yml` | markdownlint over the prose sections of tracked `.qmd` Quarto files (code chunks stripped, YAML front matter skipped natively) with a bundled default config; default 80-char line-length ceiling encourages semantic line breaks | `config-file`, `globs`, `paths-ignore`, `fail`, `max-line-length` |
| `lint-changed-lines.yml` | lintr over only the lines a PR adds or modifies (not whole changed files), so lint rules can be adopted or tightened incrementally | `path`, `install-quarto`, `use-renv`, `renv-cache-version`, `apt-packages`, `extra-packages`, `install-package`, `fail`, `file-pattern`, `lms-ref`, `install-jags`, `pr-number` |
| `lint-changed-files.yml` | lintr over a PR's changed files, a whole package, or a whole project, selected by `scope` | `scope`, `path`, `linter-call`, `linter-file`, `install-quarto`, `use-renv`, `renv-cache-version`, `apt-packages`, `extra-packages`, `install-package`, `fail`, `preinstalled-toolchain` |
| `lint-workflows.yml` | actionlint (syntax/semantics) and zizmor (security) over the caller's GitHub Actions workflows and composite actions | `path`, `actionlint-version`, `actionlint-checksum`, `zizmor-version`, `python-version`, `pedantic`, `fail` |
| `spellcheck.yml` | Spellcheck an R package's prose -- `DESCRIPTION`'s `Title`/`Description`, `man/*.Rd`, vignette sources, and root `README`/`NEWS`/`CHANGES`/`index` Markdown -- with {spelling}, accepting the package's own `inst/WORDLIST` | `path`, `exclude`, `fail`, `additional-options`, `install-quarto`, `preinstalled-toolchain` |
| `check-typos.yml` | Diff-scoped spellcheck of the files `spellcheck.yml` cannot see -- Quarto site pages, `CONTRIBUTING.md`-class Markdown, YAML, code comments, and non-R-package repos -- with crate-ci/typos | `version`, `checksums-sha256`, `path`, `config`, `globs`, `paths-ignore`, `base-ref`, `fail` |
| `summary.yml` | One-paragraph Claude summary comment on newly opened issues, using the `CLAUDE_CODE_OAUTH_TOKEN` subscription secret (skips with a job-summary note when it is absent) | `model` |
| `check-news.yml` | Enforce a `NEWS.md` changelog entry on PRs (wraps `UCD-SERG/changelog-check-action`) | `changelog`, `no-changelog-label` |
| `test-coverage.yml` | Measure R-package test coverage with `covr` and upload the Cobertura report to Codecov | `path`, `install-quarto`, `extra-packages`, `fail-ci-if-error`, `upload-test-results`, `examples-coverage`, `min-coverage`, `setup-python`, `python-version`, `not-cran`, `cluster-check` |
| `pkgdown.yml` | Build an R package's pkgdown website, and deploy it to `gh-pages` from the default branch or a tag | `path`, `extra-packages`, `deploy`, `cluster-check` |
| `check-extra.yml` | Extra R-package checks that `R CMD check` passes over: warnings as errors on examples/tests/vignettes, random test order, and a README.Rmd render that can also fail when `README.md` is stale | `path`, `extra-packages`, `install-quarto`, `check-warnings`, `check-random-order`, `check-readme`, `check-readme-freshness` |
| `r-cmd-check.yml` | Run `R CMD check` across an OS x R-version matrix, with an optional hard-dependencies-only job gated to `pull_request` | `hard`, `error-on`, `force-suggests`, `setup-julia`, `julia-project`, `setup-python`, `python-version`, `not-cran`, `apt-packages`, `brew-packages`, `brew-casks`, `install-quarto`, `linux-container`, `cluster-check`, `extra-packages`, `timeout-minutes` |
| `update-snapshots.yml` | Regenerate testthat snapshots, accept the new output, commit, and push -- the workflow only verifies the suite passes against the accepted snapshots; their correctness is judged at PR review of the pushed commit | `ref`, `runs-on`, `pr-mode`, `julia`, `extra-packages`, `apt-packages`, `preinstalled-toolchain`, `commit-message`; secret `WORKFLOW_TOKEN` |
| `claude.yml` | Agent-mode Claude Code bot: responds to `@claude` mentions, edits files, opens/updates PRs. A quoted or code-span mention starts only a cheap filter job, not the agent. | `setup-r`, `install-quarto`, `use-renv`, `apt-packages`, `pip-packages`, `checkout-submodules`, `link-skills`, `eager-pr`, `prompt-addendum`, `webfetch-allowlist-url`, `use-ai-config`, `use-posit-skills`, `plugin-marketplaces`, `plugins`, `reviewer`, `dispatch-review-on-agent-push`, `report-cost`, `trusted-bot-logins`, `dispatch-on-assignee`, `reference-repos`, `reference-repos-token`, `extra-secret-names`, `timeout-minutes` |
| `claude-code-review.yml` | Read-only Claude PR review (default stub runs on `workflow_dispatch` from `@claude review`; add `pull_request` in the caller for automatic reviews) | `runs-on`, `gate-runs-on`, `pr-number`, `prompt-addendum`, `checkout-submodules`, `submodule-paths`, `allowed-bots`, `track-progress`, `apt-packages`, `pip-packages`, `lab-manual`, `check-latex-macros`, `use-ai-config`, `use-posit-skills`, `plugin-marketplaces`, `plugins`, `reference-repos`, `reference-repos-token`, `report-cost`, `model`, `structured-verdict`, `extra-secret-names`, `timeout-minutes` |
| `claude-manage-project.yml` | Triage a newly-opened issue: apply a priority label and add it to the project board (trusted authors only) | `prompt-addendum`, `trusted-bot-logins` |
| `opposition-research.yml` | Automated opposition research: mine competitor community demand for features and file high-value opportunities as issues | `competitor`, `target-repo`, `scope-guidance`, `dry-run`, `max-issues`, `labels`, `model`, `use-ai-config`, `timeout-minutes` |
| `check-dependency-updates.yml` | Automated dependency freshness audit: mine release notes for high-value updates and file discovered opportunities as issues | `target-repo`, `dry-run`, `max-issues`, `labels`, `model`, `use-ai-config`, `timeout-minutes` |
| `gemini.yml` | Agent-mode Gemini CLI bot: responds to `@gemini` and `@gemini-cli` mentions, edits files, opens/updates PRs | `setup-r`, `install-quarto`, `use-renv`, `renv-cache-version`, `r-extra-packages`, `apt-packages`, `pip-packages`, `checkout-submodules`, `eager-pr`, `reviewer`, `mark-ready-for-review`, `prompt-addendum`, `gemini-model`, `review-workflow-file`, `extra-secret-names` |
| `gemini-code-review.yml` | Read-only Gemini PR code review (default stub runs on `workflow_dispatch` from `@gemini review`; add `pull_request` in the caller for automatic reviews) | `pr-number`, `prompt-addendum`, `checkout-submodules`, `gemini-model`, `extra-secret-names` |
| `antigravity-code-review.yml` | Automated agentic code review, security audit, or test-suite generation via Google Antigravity SDK (`google-antigravity`) | `mode`, `pr-number`, `prompt-addendum`, `trigger-policy`, `checkout-submodules`, `model`, `workload-identity-provider`, `service-account`, `gcp-project`, `gcp-location`, `max-diff-lines`, `max-diff-files`, `fail-on-error` |
| `cursor-code-review.yml` | Queue a Cursor Bugbot PR review via the Enterprise Bugbot API (`POST /bugbot/review`); success means queued | `pr-number`, `dry-run` |
| `opencode-code-review.yml` | Read-only OpenCode PR code review running the opencode CLI headless (default stub runs on `workflow_dispatch`; add `pull_request` in the caller for automatic reviews) | `pr-number`, `prompt-addendum`, `checkout-submodules`, `opencode-model`, `opencode-version`, `opencode-attempts`, `opencode-stall-seconds`, `opencode-fallback-model` |
| `ai-code-review.yml` | Multi-agent PR review: picks one configured AI agent at random and dispatches its review workflow, falling through when one can't be dispatched or fails during execution | `agents`, `pr-number`, `claude-review-workflow-file`, `gemini-review-workflow-file`, `antigravity-review-workflow-file`, `cursor-review-workflow-file`, `opencode-review-workflow-file`, `watch-timeout` |
| `small-model-agent.yml` | Small or self-hosted model PR agent: runs a small-model agent against a PR diff with bounded verification gates (`wai#39`, `ai-config#1292`) | `pr-number`, `endpoint-url`, `model`, `max-iterations`, `setup-r`, `install-quarto`, `apt-packages`, `pip-packages`, `checkout-submodules`, `run-gates`, `dry-run`, `extra-secret-names` |
| `request-dependabot-review.yml` | Request review from configured reviewers when a PR's author matches a bot actor (Dependabot by default) | `reviewers`, `bot-actor` |
| `quarto-publish.yml` | Render a Quarto site and deploy it to GitHub Pages | `path`, `setup-r`, `r-packages`, `use-renv`, `install-package`, `setup-chrome`, `tinytex`, `setup-julia`, `julia-version`, `preinstalled-toolchain`, `apt-packages`, `output-dir`, `render-profile`, `formats`, `per-file-formats`, `per-file-jobs`, `parallel-formats`, `per-file-shards`, `freeze-cache`, `page-dependencies`, `incremental-cache`, `incremental`, `incremental-xref-index-command`, `incremental-xref-index`, `freeze-cache-save-on-failure`, `deno-v8-options`, `checkout-submodules`, `pre-render-artifact`, `pre-render-artifact-path`, `require-pre-render-artifact`, `fail-on-render-warning`, `allow-render-warnings`, `forbid-log-patterns`, `max-site-mb`, `preview-redirect`, `timezone`, `timeout-minutes`, `deploy` |
| `report-failure.yml` | File an issue when a watched job fails, or comment on the issue already open for that failure | `title`, `body`, `labels` |
| `report-main-failure.yml` | Follow up on a default-branch failure: ignore cancels, re-run infrastructure failures once, otherwise file one issue per workflow | `labels` |
| `pr-ci-watchdog.yml` | Start the PR CI that never started: dispatch each named workflow with no started run on an open PR's head, on its branch with the PR's number as `pr_number`, and comment once per head | `workflows`, `min-age-minutes`, `dry-run` |
| `triage-backlog.yml` | Backlog triage: give each open issue with no priority label the label the triage plan proposes (`P1`, `P2`, or `P3`), and close nothing | `dry-run`, `ceiling`, `limit` |
| `preview.yml` | Build half of the PR-preview family: render a Quarto site in the (possibly fork) PR context and upload it + PR metadata as an artifact (read-only) | `path`, `r-version`, `r-packages`, `apt-packages`, `use-renv`, `install-package`, `setup-chrome`, `tinytex`, `setup-julia`, `julia-version`, `preinstalled-toolchain`, `submodules`, `render-profile`, `output-dir`, `formats`, `skip-docx`, `skip-formats`, `per-file-formats`, `per-file-jobs`, `per-file-without-label`, `parallel-formats`, `per-file-sample-pages`, `incremental`, `incremental-xref-index-command`, `incremental-xref-index`, `extra-preview-labels`, `fail-on-render-warning`, `allow-render-warnings`, `forbid-log-patterns`, `post-build-command`, `post-build-continue-on-error`, `timezone`, `timeout-minutes`, `detect-changed-chapters`, `changed-chapters-banner`, `highlight-changes`, `changed-chapters-glob`, `deployed-branch`, `deployed-subdir`, `changed-chapters-normalize-patterns`, `max-elements-for-pairwise`, `prune-unchanged-pages`, `prune-keep-pages`, `banner-index`, `docx-tracked-changes`, `docx-tracked-changes-glob` |
| `preview-deploy.yml` | Deploy half: on `workflow_run` completion of the build, publish the artifact to `gh-pages` and comment the preview link (base-repo context) | `pages-base-url`, `pages-base-path`, `pages-build-wait-minutes`, `max-site-mb` |
| `check-equation-renders.yml` | On the same `workflow_run` completion, crawl the build artifact with a headless browser and fail on equations MathJax can't render (no browser on a self-hosted runner) | `fail`, `max-pages`, `engine` (`@v3`) |
| `check-slide-overflow.yml` | On the same `workflow_run` completion, measure every reveal.js slide of the build artifact in a headless browser and comment on the PR with the slides that newly run past the slide's bottom or right edge | `fail`, `baseline-branch`, `comment`, `pages-base-url`, `growth` |
| `check-pdf-margins.yml` | On the same `workflow_run` completion, read every PDF handout of the build artifact and comment on the PR with the lines that the edge of a page newly cuts off | `fail`, `baseline-branch`, `comment`, `pages-base-url`, `files`, `side-margin`, `bottom-margin` |
| `check-accessibility.yml` | On the same `workflow_run` completion, run axe-core on every page of the build artifact in a headless browser, once per theme, and comment on the PR with the WCAG 2.1 A and AA violations it newly adds | `fail`, `baseline-branch`, `comment`, `pages-base-url`, `tags`, `disable-rules`, `theme-key`, `themes`, `exclude-suffixes`, `remove-selectors`, `unwrap-selectors` |
| `cleanup-pr-previews.yml` | Housekeeping: delete `gh-pages` preview directories for PRs that are no longer open, and (optionally) orphan-squash `gh-pages` to one commit so deleted snapshots stop bloating the repo | `preview-dir`, `compact-history`, `publish-workflow`, `wait-for-publish`, `idle-days` |
| `altdoc-multiversion-docs.yml` | Render an altdoc-based R package's Quarto docs and deploy multiple versions side by side on `gh-pages` (`/dev/`, `/latest-tag/`, `/vX.Y.Z/`, plus PR previews and a root redirect) | `r-packages`, `needs`, `apt-packages`, `setup-julia`, `checkout-submodules`, `default-branch`, `quarto-config-path`, `docs-base-url`, `preview-branch`, `timeout-minutes`, `rewrite-pr-preview-links`, `rewrite-issue-links`, `dispatch-version`, `dispatch-release-tag`, `legacy-paths`, `root-landing-target`, `version-dropdown-title-template`, `version-in-navbar-title`, `install-jags` |
| `bump-submodule.yml` | Update a named submodule to its upstream HEAD and open a PR when the pointer moves | `submodule-path`, `remote-branch`, `base-branch`, `pr-branch` |
| `update-quarto-extensions.yml` | Update vendored Quarto extensions in-place to upstream semver tags and open a PR when newer versions are available | `extension-repos`, `extensions-dir`, `base-branch`, `pr-branch`, `labels`, `dry-run`, `allow-local-edits` |
| `sync-shared-fragments.yml` | Vendor files from upstream repos (each pinned to a commit, recorded in a manifest) and open a PR when they change -- avoids a recursive mutual submodule | `bundles`, `skip-files`, `source-repo`, `source-ref`, `source-paths`, `dest-dir`, `dest-files`, `manifest-path` |
| `sync-upstream.yml` | Merge an upstream repo's branch into a fork and open a PR when the merge brings changes -- keeps a fork current while preserving its own changes | `upstream-repo`, `upstream-branch`, `base-branch`, `pr-branch`, `fail-on-conflict` |
| `bump-dev-version.yml` | Bump an R package's `DESCRIPTION` dev-version counter after every merge to `main`, and open/auto-merge a PR to carry it in -- so PRs never need to touch `Version:` themselves | `runs-on`, `description-path`, `base-branch`, `pr-branch`, `auto-merge`, `dry-run`, `pr-labels` |
| `version-check.yml` | Fail a PR whose `DESCRIPTION` `Version:` differs from the base branch's -- pairs with `bump-dev-version.yml` | `description-path`, `no-version-increment-label`, `bump-branch`, `preinstalled-toolchain` |

**Choosing the runner.**
Every `check-*` and `lint-*` workflow that takes no secrets,
plus `check-secrets.yml`, `cleanup-pr-previews.yml` and `annotation-gate-run.yml`,
accepts a `runs-on` input (default empty: the caller's `CI_RUNNER` variable if set, else `ubuntu-latest`),
so a private repository that sets `CI_RUNNER` to its self-hosted label runs every gha job there
while GitHub-hosted minutes are unavailable.
gha ignores `CI_RUNNER` for a public repository's events (it reads `github.event.repository.private`),
but leave it unset at the repository and the organization level in every public repository anyway.
The build workflows `preview.yml`, `preview-deploy.yml` and `quarto-publish.yml`
accept it too, for every job they run.
`preview.yml` and the build job of `quarto-publish.yml` read a `CI_RUNNER_HEAVY` variable before `CI_RUNNER`,
so a private repository can send its renders to a different runner label ([#1563](https://github.com/Morrison-Lab/gha/issues/1563)).
When a private repository's `CI_CLUSTER_RENDER` variable is `true`, those two jobs render on the cluster even if the caller leaves `cluster-render` off,
and read `CI_RUNNER_CLUSTER` (the submit-only runners' label) before `CI_RUNNER_HEAVY`.
The variable never applies with `use-renv` or `setup-chrome`, which the cluster image lacks, or to a preview PR labelled `preview:runner`,
and a repository opts out by setting its own `CI_CLUSTER_RENDER` to `false` ([#2007](https://github.com/Morrison-Lab/gha/issues/2007)).
`CI_CLUSTER_CHECK` does the same for the cluster jobs of `r-cmd-check.yml` and `test-coverage.yml`,
and for the build of `pkgdown.yml`,
which run in the R-package image named by `CI_CLUSTER_RPKG_IMAGE` and `CI_CLUSTER_RPKG_IMAGE_FILE`
([#1640](https://github.com/Morrison-Lab/gha/issues/1640)).
To keep every cluster job off a node where jobs start and then hang,
put the node's full name, such as `c-0-0.cluster.cs.wwu.edu`, in the organization variable `CI_CLUSTER_EXCLUDE_NODES`.
Separate several names with spaces or commas.
Each organization needs its own copy, because a workflow reads the variables of the repository that calls it.
A repository's own variable of that name replaces the organization's list
([#2312](https://github.com/Morrison-Lab/gha/issues/2312)).
A workflow that calls the `condor-batch` or `student-copy-render` action itself sets `CONDOR_EXCLUDE_NODES` in its job's `env:`.
When the cluster job of `r-cmd-check.yml` runs, its matrix drops the `ubuntu-*` cells of `config`,
so only the macOS and Windows cells run on hosted machines.
Never point a public repository at a self-hosted runner,
because a pull request from a fork can run arbitrary code on it
([#1167](https://github.com/Morrison-Lab/gha/issues/1167)).

## Permissions

A called reusable workflow cannot hold more `GITHUB_TOKEN` permissions than the
caller grants, and most repos default to a **read-only** token. So workflows
that need to write must have the **caller** grant it on the calling job:

- `check-links` (opens an issue on `main` failures) → grant `issues: write`,
  `pull-requests: read`, `contents: read`.
- `report-failure` (files or updates the issue tracking a failing workflow) →
  grant `issues: write` on the reporting job only; the job it watches keeps
  its own permissions.
- `report-main-failure` (re-runs an infrastructure failure once, otherwise
  files or updates the issue tracking a failing workflow) → grant
  `issues: write` and `actions: write` on the reporting job only.
- `pr-ci-watchdog` (dispatches missing PR CI and comments on the PR) → grant
  `actions: write`, `issues: write`, `checks: read`, `pull-requests: read`,
  `contents: read`.
- `triage-backlog` (adds priority labels to open issues) → grant
  `issues: write`, for a dry run too.
- `summary` (comments on issues, runs Claude through `claude-code-action`) → grant `issues: write`,
  `contents: read`; pass `secrets: inherit` for `CLAUDE_CODE_OAUTH_TOKEN`.

- <!--readonly-workflows:begin-->`annotation-gate`, `check-ai-tells`, `check-bibliography-dois`, `check-code-messages`,
  `check-code-similarity`, `check-dependency-graph`, `check-duplicate-roxygen`, `check-equation-renders`, `check-extra`,
`check-formatting`, `check-informal-definitions`, `check-junk-files`, `check-literal-math-letters`, `check-wikipedia-further-reading`, `check-redundant-citations`, `check-self-credits`, `check-one-div-per-subfile`, `check-geometric-figures`, `check-heading-levels`, `check-heading-titles`, `check-result-titles`, `check-title-references`, `check-self-reference`, `check-page-length`, `check-heading-siblings`, `check-figure-placement`, `check-div-ids`, `check-multipart-exercises`, `check-rubric-checklists`, `check-python-qmd-chunks`, `check-single-ask-parts`, `check-split-solutions`, `check-restated-results`, `check-results-in-remarks`, `check-result-definition-links`, `check-corollary-sources`, `check-definition-expectation`, `check-extracted-lemmas`, `check-definition-equations`, `check-hybrid-sentences`, `check-joined-clauses`, `check-back-references`, `check-inline-examples`, `check-equation-runs`, `check-hardcoded-values`, `check-nested-resource-callouts`, `check-format-output-files`, `check-def-title-synonyms`, `check-def-wiktionary`, `check-bare-yes-no`, `check-code-fold`, `check-base-r-tabs`, `check-serial-comma`, `check-exercise-background`, `check-exercise-question-paragraph`, `check-removed-content`, `check-source-credits`, `check-exercise-ends-with-task`, `check-key-equations-displayed`, `check-definite-antecedents`, `check-iterate-subscripts`, `check-ball-neighborhoods`, `check-index-parens`, `check-number-sets`, `check-raw-operatorname`, `check-bare-mid`, `check-recall-links`, `check-undefined-notation`, `check-mixed-macro-forms`, `check-prose-symbols`, `check-precedence-parens`, `check-double-inequalities`, `check-prose-math-relations`, `check-r-head`, `check-language-suffix-names`, `check-term-links`, `check-paired-file-change`, `check-local-macros`, `check-fform-paren`, `check-macro-expansions`, `check-write-idiom`, `check-avoided-words`, `check-proof-statements`, `check-gradient-lhs`, `check-math-definitions`, `check-caller-permissions`, `check-exm-figures`, `check-lab-exposition`, `check-lab-method`, `check-contour-3d`, `check-static-figures`, `check-function-graphs`, `check-axis-titles`, `check-visualization-figures`, `check-tree-lists`, `check-outtakes-duplicates`, `check-duplicate-definitions`, `check-search-shortcut`, `check-self-contained-captions`, `check-def-commentary`, `check-unexplained-contrasts`, `check-unexplained-choices`, `check-solution-citations`, `check-exercise-before-result`, `check-pr-size`, `check-pr-concerns`, `check-tautological-equations`, `check-double-transposes`, `check-citation-authors`, `check-swallowed-citations`, `check-link-citations`, `check-citation-locators`, `check-chunk-options`, `check-ojs-blocks`, `check-python-requires`, `check-notes-name-links`, `check-crossref-targets`, `check-deleted-files`, `check-synced-files`, `check-quoted-titles`, `check-list-markers`, `check-example-placement`, `check-table-captions`, `check-nested-python-calls`, `check-legend-position`, `check-page-figures`, `check-citation-placement`, `check-template-identity`, `check-generated-files`, `check-lone-subfloats`, `check-stub-sections`, `check-bitmap-figures`, `check-equation-labels`, `check-figure-alt-text`, `check-figure-keys`, `check-silent-chunks`, `check-step-reasons`, `check-one-repo-only`, `check-page-prefixed-links`, `check-stranded-transitions`, `check-forward-crossrefs`, `check-submodule-includes`, `check-orphaned-submodules`, `check-sources-record`, `check-csv-width`, `check-answer-space`, `check-derivations`, `content-checks`, `check-simulated-data`, `check-coef-subscripts`, `check-cdf-steps`, `check-nav-sync`, `check-errata-label`,
  `check-merge-drops`,
  `check-new-line-breaks`, `check-news`, `check-note-sheet-rows`,
  `check-non-standard-chars`, `check-one-function-per-file`, `check-orphaned-images`, `check-phi`,
  `check-cross-site-links`, `check-python-package`, `check-quarto-book`, `check-quarto-links`, `check-quarto-manuscript`, `check-quarto-prose`, `check-quarto-website`,
  `check-r-package`, `check-repo-hygiene`, `check-secrets`, `check-source-overlap`,
  `check-typed-output`, `check-typos`,
  `cursor-code-review`, `lint-changed-files`, `lint-changed-lines`, `lint-markdown`, `lint-qmd`,
  `lint-workflows`, `lint-yaml`, `preview`, `r-cmd-check`, `spellcheck`, `student-qmd`, `test-tools`,
  `test-coverage`, `version-check`<!--readonly-workflows:end--> → only
  `contents: read`.
  Grant it on the calling job all the same, as the stubs do:
  zizmor and CodeQL flag a caller with no `permissions:` block.
  This list is checked against the workflows' own `permissions:` blocks by
  `.github/workflows/scripts/tests/run-permissions-docs-tests.py`; keep the
  markers around it.
  `test-coverage` additionally takes an optional `CODECOV_TOKEN` secret, and
  `cursor-code-review` a `CURSOR_API_KEY` secret, each passed through the
  caller's `secrets:` block.
- `update-snapshots` (pushes the snapshot-update commit back to the branch) →
  grant `contents: write`.
- `quarto-publish` (deploys to the `gh-pages` branch, which Pages serves) →
  grant `contents: write`, and set Settings → Pages → Source = "Deploy from a
  branch", branch `gh-pages` / `(root)` once. Grant `contents: write` even with
  `deploy: false` -- the deploy job is part of the workflow, so the caller must
  grant its permissions even when it is skipped.
- `pkgdown` (deploys to `gh-pages`) → grant `contents: write`, also with
  `deploy: false`, and set the same Pages source once.
- `altdoc-multiversion-docs` (deploys to `gh-pages`, comments PR previews, and
  rewrites rendered links) → grant `contents: write`, `pull-requests: write`,
  and `issues: write`, and set Settings → Pages → Source = "Deploy from a
  branch", branch `gh-pages` / `(root)` once.
- `claude` (pushes branches, opens PRs, dispatches the review workflow) → grant
  `contents: write`, `pull-requests: write`, `issues: write`, `id-token: write`,
  `actions: write`, and add either the `CLAUDE_CODE_OAUTH_TOKEN` or
  `ANTHROPIC_API_KEY` secret.
  - **Optional:** if Claude will edit files under `.github/workflows/`, also add
    a `WORKFLOW_TOKEN` secret (a PAT or GitHub App token with `contents:write` +
    `workflows:write`). The integrated `GITHUB_TOKEN` cannot push workflow-file
    changes --
    GitHub rejects them without the `workflows` scope. Repos that never

    touch `.github/workflows/` can omit it; pushes fall back to `GITHUB_TOKEN`.
    Note that, unlike `GITHUB_TOKEN`, a PAT/App-token push **does** trigger other
    `push`-based workflows, so enabling `WORKFLOW_TOKEN` can set off extra CI runs.
    When the secret is absent and Claude does edit a workflow file, the rejected
    push is reported as an error naming this secret, and Claude's commits are
    posted to the thread as a `git format-patch` so they survive the run.
  - **Optional:** set `checkout-submodules: true` so Claude can read submodule
    contents. Public submodules clone anonymously; private ones additionally need
    a `SUBMODULES_TOKEN` secret.
- `gemini` (pushes branches, opens PRs, dispatches the review workflow) → grant
  `contents: write`, `pull-requests: write`, `issues: write`, `id-token: write`,
  `actions: write`, and add the `GEMINI_API_KEY` secret.
  - **Optional:** if Gemini will edit files under `.github/workflows/`, also add
    a `WORKFLOW_TOKEN` secret.
  - **Optional:** set `checkout-submodules: true` so Gemini can read submodule
    contents. Public submodules clone anonymously; private ones additionally need
    a `SUBMODULES_TOKEN` secret.
- `claude-code-review` (read-only review) → grant `contents: read`,
  `pull-requests: write`, `issues: write`, `actions: read`,
  `checks: read` (required by the model job as of `@v3`),
  and either the `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` secret.
  The model job's `GITHUB_TOKEN` has no write scopes
  (`contents` / `pull-requests` / `issues` / `actions` / `checks: read`);
  write is confined to jobs that never run the model
  (`gather-context` stashes reviewers and posts
  the early dispatch notice; `post-review` downloads the review artifact
  and comments) (gha#580).
  `actions: read` is required on the caller: a `permissions:` block sets
  unspecified scopes to none, and `post-review` needs it to download the
  packed artifact.
  The reviewer is denied the `github_ci` MCP server and the other tools
  that read CI state, because it reviews the PR's content, not CI
  (gha#2332).
  Grant `checks: read` whichever tag you pin.
  `actions: read` covers workflow runs but not
  `GET .../commits/{ref}/check-runs`,
  so without `checks: read` the reviewer's check-status reads fail with
  HTTP 403 and a clean diff can be reported as blocked
  (ucdavis/bcs#964).
  The model job briefly lost this scope on `@v2`: a called workflow
  cannot request a permission its caller lacks, so the run ends in
  `startup_failure` before any job begins, and `@v2`'s original grant of
  `checks: read` on the model job broke startup for 17 of the 18
  repositories pinning this workflow at `@v2` that had not yet added the
  caller-side grant above
  ([gha#831](https://github.com/Morrison-Lab/gha/issues/831)).
  Dropping the scope from the model job un-broke those callers but
  reopened the 403 for everyone -- which is what
  [`v3`](https://github.com/Morrison-Lab/gha/issues/833) fixes by
  reinstating it there, now that the caller-side grant above is
  established practice.
  Keep granting `checks: read` regardless:
  it is optional at `@v2`
  (which no longer requests it, per gha#832)
  but required by the model job at `@v3`.
  A Dependabot bump from `@v2` to `@v3` is where a missing grant shows up,
  and it shows up as an absence:
  the bumped run ends in `startup_failure`,
  so the PR carries no review check at all rather than a red one.
  Add `checks: read` to the caller job in that same PR before merging it
  ([gha#1006](https://github.com/Morrison-Lab/gha/issues/1006);
  measured on Morrison-Lab/mds#78).

  - **Optional:** set `checkout-submodules: true` so the reviewer can read
    submodule contents instead of reporting them as uninitialized. Public
    submodules clone anonymously; private ones additionally need a
    `SUBMODULES_TOKEN` secret.

- `cursor-code-review` (queues a Cursor Bugbot review) is read-only, above,
  but does need the `CURSOR_API_KEY` secret (Enterprise, `admin:*` scope).
  Bugbot posts with the Cursor GitHub App, so this workflow needs no write
  permission on the PR.

- `opencode-code-review` (read-only OpenCode PR review) → grant `contents: read`,
  `pull-requests: write`, `issues: write`, and set an `OPENCODE_API_KEY`
  secret (an [OpenCode Zen](https://opencode.ai/zen) API key; free-tier
  models are available, but a private repository's default model needs an
  [OpenCode Go](https://opencode.ai/docs/go) subscription).
  Without the secret, reviews skip gracefully with a warning comment on each
  PR.
  The agent runs with edit/bash/webfetch/websearch denied, reads the diff as an
  attachment and the checkout for context, and posts its review through the
  workflow -- it never touches git or `gh`.

  - **Optional:** set `checkout-submodules: true` so the reviewer can read
    submodule contents instead of reporting them as uninitialized.
    Public submodules clone anonymously; private ones additionally need a
    `SUBMODULES_TOKEN` secret.

- `ai-code-review` (selects the first available AI reviewer and dispatches its
  review workflow) → grant `contents: read`, `pull-requests: read`,
  `issues: read`, `actions: write`, and pass the secrets of whichever agent
  review workflows are installed (see
  [`examples/ai-code-review.yml`](examples/ai-code-review.yml)).
  `issues: read` is required since the delivery classifier's comment scan
  landed ([gha#638](https://github.com/Morrison-Lab/gha/pull/638));
  a caller missing it fails at parse time with no API-visible diagnostic
  ([gha#685](https://github.com/Morrison-Lab/gha/issues/685) -- see
  [Widening permissions is a breaking change](#widening-permissions-is-a-breaking-change) under Versioning below).

- `gemini-code-review` (posts the Gemini review) → grant `contents: read`,
  `pull-requests: write`, `issues: write`, `id-token: write`, and the
  `GEMINI_API_KEY` secret.

  - **Optional:** set `checkout-submodules: true` so the reviewer can read
    submodule contents; private submodules additionally need a
    `SUBMODULES_TOKEN` secret.

- `antigravity-code-review` (posts the Antigravity review) → grant
  `contents: read`, `pull-requests: write`, `issues: write`,
  `id-token: write`, and the `GEMINI_API_KEY` secret.

  - **Optional:** set `checkout-submodules: true` so the reviewer can read
    submodule contents; private submodules additionally need a
    `SUBMODULES_TOKEN` secret.

- `small-model-agent` (posts the small-model agent's PR comment) → grant
  `contents: read`, `pull-requests: write`.

- `claude-manage-project` (files issues and updates the project board) →
  grant `contents: read`, `issues: write`, `repository-projects: write`, and
  add the `CLAUDE_CODE_OAUTH_TOKEN` secret (required).

- `opposition-research` (mines competitor feature demand and files opportunity
  issues) → grant `contents: read`, `issues: write`, and pass either
  `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY`.

- `check-dependency-updates` (audits dependencies and files update issues) →
  grant `contents: read`, `issues: write`, and pass either
  `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY`.

- `preview-deploy` (deploy half, pushes `gh-pages` + comments) → grant
  `contents: write`, `pull-requests: write`, `actions: read`.
  The `preview` build half is read-only, above.

- `check-equation-renders` downloads the build artifact, so a caller that
  narrows below the read-only default token still needs `actions: read`
  alongside `contents: read`.

- `check-slide-overflow` downloads the build artifact and comments on the PR,
  so grant `contents: read`, `actions: read`, and `pull-requests: write`.

- `check-pdf-margins` downloads the build artifact and comments on the PR,
  so grant `contents: read`, `actions: read`, and `pull-requests: write`.

- `check-accessibility` downloads the build artifact and comments on the PR,
  so grant `contents: read`, `actions: read`, and `pull-requests: write`.

- `check-news` reads the PR's labels live for its skip-label exemption, so a
  caller that narrows below the read-only default token still needs
  `issues: read` and `pull-requests: read` alongside `contents: read`.

- `version-check` reads the PR's labels live for its `no version increment`
  exemption, so a caller that narrows below the read-only default token still
  needs `pull-requests: read` alongside `contents: read`.
  Not `issues: read`: that scope alone returned 403 on the same call
  ([gha#724](https://github.com/Morrison-Lab/gha/issues/724)), because GitHub
  authorizes a label read on an issue object that is a pull request against
  the pull-requests permission.

- `cleanup-pr-previews` (commits deletions to `gh-pages` and queries
  workflow runs to verify deployment before pruning) → grant
  `contents: write`, `pull-requests: read`, `actions: read`.
- `bump-submodule`, `sync-shared-fragments`, `sync-upstream` (open a PR) → grant
  `contents: write`, `pull-requests: write`, and enable Settings → Actions →
  General → "Allow GitHub Actions to create and approve pull requests" so the
  integrated `GITHUB_TOKEN` can open the PR. For private submodules,
  `bump-submodule` also needs a `SUBMODULES_TOKEN` secret; `sync-upstream` takes
  an `UPSTREAM_TOKEN` for a private upstream. Add a `WORKFLOW_TOKEN` only to push
  to a protected branch; otherwise pushes fall back to `GITHUB_TOKEN`.
- `request-dependabot-review` (requests a reviewer on the PR) → grant
  `pull-requests: write`.
- `bump-dev-version` (opens/auto-merges a PR) → grant `contents: write`,
  `pull-requests: write`, and the same "Allow GitHub Actions to create and
  approve pull requests" setting as above; enable "Allow auto-merge" too for
  its default `auto-merge: true`. Add a `WORKFLOW_TOKEN` to push to a protected
  branch, and -- when `auto-merge` runs against required status checks -- to let
  the bump PR's checks run so it can merge at all (a `GITHUB_TOKEN`-authored PR's
  checks never report; see the reference page).
  A fine-grained PAT needs **Pull requests: Read and write** on that secret in
  addition to **Contents: write**.
  The workflow probes pull-request write access before any bump work.
  Its `version-check` counterpart is read-only, above.

The stubs in [`examples/`](examples) already include the right `permissions:`
blocks -- copy them as-is.

The two Claude workflows are a pair: an `@claude review` mention (or any commit
Claude pushes) routes through `claude.yml`, which dispatches `claude-code-review.yml`
via `workflow_dispatch`. Install both, and keep the review stub named
`claude-code-review.yml` (or set `claude.yml`'s `review-workflow-file` input to
match) so the dispatch resolves.

The `examples/claude-code-review.yml` stub defaults to this mention-triggered
path only (no automatic `pull_request` trigger).
Add `pull_request` in that stub if you want automatic review on each PR update
(note that GitHub suppresses `pull_request` runs for PRs with merge conflicts; gha#859).

Do not declare a `concurrency:` block reusing the callee's group in caller
stubs for review workflows (`claude-code-review.yml`,
`gemini-code-review.yml`, `antigravity-code-review.yml`,
`cursor-code-review.yml`, `opencode-code-review.yml`, `ai-code-review.yml`).
The reusable workflows manage per-PR concurrency internally on their review
jobs.
A caller block with a PR-scoped group name deadlocks GitHub Actions against
the nested job's group and cancels the run
([gha#437](https://github.com/Morrison-Lab/gha/issues/437)).
Both caller placements do it -- a top-level block, and one on the calling
job itself.
`audit_example_concurrency.py` checks these groups across their candidate
evaluated runtime values, flagging callers that declare colliding PR-scoped
group names ([gha#822](https://github.com/Morrison-Lab/gha/issues/822)).
The same rule covers the gh-pages family (`quarto-publish.yml`, whose deploy job declares `group: gh-pages-main`,
`cleanup-pr-previews.yml`,
`altdoc-multiversion-docs.yml`), whose deploy or cleanup job declares
`group: gh-pages`:
a caller-level `concurrency: { group: gh-pages }` deadlocks the same way,
and there the job fails with no runner, no steps, and no log, so the site
silently stops publishing
([gha#809](https://github.com/Morrison-Lab/gha/issues/809)).
`audit_example_concurrency.py` fails `_selftest.yml` when any stub under
`examples/` (or dogfood caller under `.github/workflows/`) declares a group
its called workflow already declares -- on either side's two placements,
so the stub's top level or its calling job against the callee's jobs or the
callee's own top level.
Expressions inside `${{ }}` are evaluated across ternary and fallback
branches, catching both literal constant collisions and expression-valued
collisions like review-family stubs and multiversion docs.

You can also start a review **directly**, without waking the `@claude` agent, by
commenting `/review` at the start of a PR comment -- but that path is opt-in:
enable the `issue_comment` trigger in `examples/claude-code-review.yml` first.
Then `claude-code-review.yml` listens for that comment and re-dispatches its own
`workflow_dispatch` review of the PR, and it works for
`OWNER`/`MEMBER`/`COLLABORATOR` commenters once the workflow is on your default
branch (widen the caller `if:` with a bot-login allowlist if a GitHub App such
as `cursor[bot]` should be able to post `/review`.
App comments usually have `author_association: NONE`.
It's a slash command rather than an `@claude review` mention on
purpose: any `@claude` substring would also trigger `claude.yml`, so the slash
command keeps the direct path independent.

For `@claude` / `@claude review` from an App bot, pass the same logins to
`claude.yml`'s `trusted-bot-logins` input **and** mirror them in the caller
job `if:` -- the reusable gate alone never runs if the caller skips first.

That reasoning holds only while `claude.yml` is enabled.
If you have switched the agent **off**, nothing answers `@claude` at all, and a
mention produces a one-second run with every job skipped and no comment posted.
In that case do two things, not one: enable the `issue_comment` trigger in the
stub, and set the repository variable `CLAUDE_AGENT_DISABLED` to `true`.
`dispatch-on-comment` only ever runs on an `issue_comment` event, so the
variable on its own changes nothing, and you get the same silence.
With both in place the stub accepts `@claude review` alongside `/review`.
Leave the variable unset whenever the agent is live, or both workflows answer
the same mention and dispatch two paid reviews of possibly different heads.

## Claude session visibility

GHA sessions (both `claude.yml` and `claude-code-review.yml`) run as headless
CI jobs and **cannot be remote-controlled or observed** from the
[claude.ai](https://claude.ai) web interface. The CLI's "Join session" feature
requires a live interactive terminal; `anthropics/claude-code-action` has no
parameter to enable it, and GitHub Actions runners don't expose that hook.

The table below lists what is available instead. Its "Action argument" column
gives the argument passed to `anthropics/claude-code-action`; these are **not**
caller-facing `workflow_call` inputs unless the "Caller-configurable?" column
says so.

| Feature | Action argument | Caller-configurable? |
|---|---|---|
| Live progress tracking comment on the PR | `track_progress` | No -- forced off (gha#580). Tag mode posts during the model turn, which needs a writable token in that job. The `track-progress` input is still declared so existing callers do not fail at the call gate, but it is ignored. The posting job submits the summary after the model finishes. Not used in `claude.yml`. |
| Full Claude SDK output in the job log | `show_full_output` | Yes -- driven by the `show-full-output` input of `claude-code-review.yml` (note the hyphen; off by default, turn on to diagnose silent auth / quota failures). Not surfaced in `claude.yml`. |
| Resume a prior session | `session_id` (internal step output of `anthropics/claude-code-action`) + `--resume` in `claude_args` | No -- neither reusable workflow declares `session_id` as a `workflow_call` output, so session resume is not available to consumers of `claude.yml` or `claude-code-review.yml`. |
| Dollar cost of the run | n/a (action *output*, not an argument) -- `total_cost_usd` on the execution output's `result` event | Yes, indirectly -- verified against `anthropics/claude-code-action` v1.0.162 (the SHA this repo pins): `src/entrypoints/format-turns.ts` writes the cost only to `GITHUB_STEP_SUMMARY`, and `src/github/operations/comment-logic.ts`'s comment builder receives `total_cost_usd` but never reads it when composing the comment. Both workflows extract that output and post it in a comment instead, gated on the `report-cost` input (default `true`). |

## PHI scanning (`check-phi`)

`check-phi` is a **heuristic tripwire, not a HIPAA compliance tool.** It flags
patterns that should almost never be committed -- US Social Security numbers,
medical record numbers, dates of birth, study/participant identifier literals,
and PHI-suggestive column headers in
delimited data files (`.csv`/`.tsv`/`.psv`) -- so a human reviews before the
data merges. It is tuned for high precision (few false positives), so it will
miss free-text PHI such as patient names. The `phone` and `email` detectors
exist but are **off by default** (too noisy in source); enable them via the
`detectors` input.

- **Diff-scoped on PRs.** Only lines *added* by the PR are scanned, so existing
  fixtures don't re-trip the check on unrelated edits. `push` runs scan the
  whole tracked tree (`git ls-files`).
- **Values are never printed.** A leaked identifier in a CI log is still a leak,
  so findings report only `file:line:col` and the detector name -- never the
  matched text. Findings appear as inline annotations on the PR.
- **Suppressing false positives** (e.g. synthetic test data): add a `phi-allow`
  comment on the line, or list a regex matching the value in an allowlist file
  (defaults to `.github/phi-allowlist.txt` when present; override with the
  `allowlist-file` input). Use `fail: false` to downgrade to warnings.

## Secret scanning (`check-secrets`)

`check-secrets` is `check-phi`'s counterpart for **credentials**.
`check-phi` detects identifiers and has no notion of a password or a token,
so a committed credential passes it cleanly.
This one runs [gitleaks](https://github.com/gitleaks/gitleaks) over the
repository,
catching API tokens, private keys, and high-entropy password assignments.

It shares `check-phi`'s stance in most respects,
and departs from it in three that matter.

- **It scans history, not the diff.**
  Every other check here is diff-scoped,
  so a fixture committed long ago does not re-trip it.
  That is the wrong default for a credential:
  a secret committed and then removed in a later commit is still exposed,
  because the orphaned commit stays fetchable through the GitHub API until
  the repository is garbage-collected.
  So the caller must check out with `fetch-depth: 0`,
  and a shallow clone is **refused** rather than reported clean on a partial
  scan.
  The scan reaches further than "history" suggests, too:
  gitleaks defaults to `git log -p -U0 --full-history --all`,
  so it covers **every ref** the checkout holds rather than only `HEAD`'s
  ancestry.
  A finding can therefore name a commit that is not an ancestor of the PR's
  own head,
  which is right for a credential -- an exposed one is exposed wherever it
  sits.
  Narrow it with `log-opts` only deliberately.
- **It blocks by default** (`fail: true`),
  where non-blocking prose checks only annotate.
  A leaked credential is not a style nit.
- **Its `paths-ignore` patterns are Go regexes, not globs**,
  because they become gitleaks allowlist entries directly,
  and gitleaks matches them **unanchored**.
  So `docs` suppresses every path containing that substring,
  `mydocs-secrets.env` included;
  anchor with `^` when that matters.
  Write `tests/fixtures/`, not `tests/fixtures/**`.
  The two glob forms fail differently, which is why the check warns rather
  than trusting you to notice:
  `**` does not compile, since Go rejects nested repetition,
  but a trailing `/*` is a perfectly valid regex that silently widens the
  match.

Otherwise it behaves as `check-phi` does.
**Values are never printed** -- a credential in a CI log is still a
credential -- so findings report only the rule, `file:line`, and the commit.
Suppress a false positive with a `gitleaks:allow` comment on the line,
a fingerprint in a `.gitleaksignore` file,
a regex in the `allowlist-file`
(defaults to `.github/secrets-allowlist.txt` when present;
one regex per line, and a comma there is regex syntax rather than a
separator, so a `{16,20}` quantifier is safe),
or a path in `paths-ignore`.
A line in `.github/workflows/` or `.github/actions/` setting the
`exclude-keys` or `bib-exclude-keys` input of gha's own bibliography checks is
always suppressed, since the `generic-api-key` rule reads a BibTeX key there as
a credential (gha#2113).
Site-specific credential formats the default ruleset does not know go in a
gitleaks TOML named by the `config` input (`.gitleaks.toml` by default),
which the generated config extends rather than replaces.

Two limits worth stating plainly.

**It complements GitHub's native secret scanning; it does not replace it.**
That is a repository setting,
it evaluates pushes rather than running as a PR check,
and no reusable workflow can supply it.
Enable both.

**Neither substitutes for rotating an exposed credential.**
Rewriting history does not un-expose one.
Treat any value this check names as compromised,
and rotate it before doing anything else.

### Why not `gitleaks/gitleaks-action`

The vendor's own action is proprietary:
its `action.yml` carries a commercial EULA header,
and its README states `GITLEAKS_LICENSE` is "required for organizations,
not required for user accounts".
Every consumer of this repo is an organization.
The gitleaks **CLI** is MIT,
so the composite installs the official release binary instead.
Integrity comes from one pinned constant:
the release's own `checksums.txt` is fetched and compared against the
`checksums-sha256` input,
and only then trusted to verify the platform tarball --
one value covering every architecture.
Bump `version` and `checksums-sha256` together.

## PR previews (`preview` family)

The PR-preview family publishes a rendered Quarto site for each open PR to a
`pr-preview/pr-<n>/` directory on `gh-pages`. It is **four** cooperating
workflows -- install all four stubs from [`examples/`](examples):

1. **`preview.yml`** (build) -- triggered on `pull_request`. Renders the site and
   uploads it plus the PR metadata as a `pr-preview-site` artifact. Runs
   **read-only** in the (possibly fork) PR context, so it can't write to the
   base repo.
2. **`preview-deploy.yml`** (deploy) -- triggered on `workflow_run` completion of
   the build. Downloads the artifact and publishes it to `gh-pages` in the
   **base-repo** context (where the token can write), then comments the preview
   link on the PR.
3. **`check-equation-renders.yml`** -- also triggered on `workflow_run`
   completion of the build. Downloads the same artifact and crawls it with a
   headless browser, failing when MathJax can't typeset an equation -- a failure
   mode invisible to the Quarto/pandoc build log, since MathJax only runs
   client-side.
   Runs independently of the deploy (no `gh-pages` write needed),

   not sequenced after it.
4. **`cleanup-pr-previews.yml`** (housekeeping) -- scheduled. Removes preview
   directories for PRs that have closed. Set `compact-history: true` to also
   orphan-squash `gh-pages` to a single commit each run, so the deleted
   snapshots don't accumulate and bloat the repo (branch-based Pages only).

The build/deploy split is a **trust boundary**: untrusted fork code only ever
runs in the read-only build half, while the privileged `gh-pages` push happens
in the deploy half against base-repo code. Don't collapse them into one job.

Two wiring requirements:

- The deploy stub's and the equation-check stub's `on: workflow_run: workflows:`
  value **must match the build stub's `name:`** (all default to `Quarto Preview
  Build` in the examples). That string is how `workflow_run` finds the build.
- `workflow_run` and `schedule` triggers only fire for the copy of the file on
  the **default branch**, so previews and cleanup don't take effect until the
  stubs are merged to `main`.

The build half is parameterized for non-rme consumers (R version, the apt
package list, renv on/off, `R CMD INSTALL .` on/off, Chrome, submodules, render
profile).
With no `formats`, a preview renders HTML only, so set `formats: default`,
as the stub does, to render slide decks and the other formats of `_quarto.yml`.
Label-gated extras are preserved: add `preview:pdf`, `preview:docx`,
or `preview:revealjs` to a PR to render those formats too, and `clear freezer`
to bypass the Quarto freeze cache (ensure caller workflows subscribe to
both `labeled` and `unlabeled` event types to react to label changes, and
configure `extra-preview-labels` with a JSON array string to extend the
label allowlist for custom triggers).
`preview:runner` is a build label too, since it moves a private repository's build off the cluster.
A label the build does not read, such as `ai-authored`, gets a concurrency group of its own,
so it neither starts a build nor cancels one (gha#1998).
So a caller needs no workflow-level `concurrency` group, and one that copies the build-label list goes stale when the list changes.
After restoring the freeze cache, the build drops the frozen results of every
page whose own file, included subfiles, or named files (named by the page, or
by a script it names) changed since the
cached render (`preview/prune-stale-freeze.py`), so `clear freezer` is no
longer needed when only a subfile changed; `quarto-publish.yml` does the same
when `freeze-cache` is on.
It also drops those of every page that embeds a changed file.
The same goes for a page whose code reads a changed file,
even when a script the page names does the reading.
A file that a page reads without naming it, such as one passed to
`knitr::knit_child()` by a computed path, needs a `<glob> <page>` pair in
`incremental-page-dependencies` (previews) and `page-dependencies` (publishes).
By default (`freeze-cache-save-on-failure: true`), a failed render still saves
the cache, so a re-run resumes from the pages that already executed;
pass `false` to skip that.
A publish with `freeze-cache: true` also seeds new PRs' previews, which fall
back to the default branch's latest cache.
Repos with bespoke build pipelines or custom post-render steps can maintain
a local build workflow and still use `preview-deploy.yml` and
`cleanup-pr-previews.yml` by producing the three-file `pr-preview-site` artifact
(`site/`, `meta/pr-number.txt`, and `meta/action.txt`).

## Large PDF passes (`quarto-publish` `per-file-formats`)

Decision (2026-10-22, [gha#1170](https://github.com/Morrison-Lab/gha/issues/1170)):
a format that exhausts Quarto's Deno heap is rendered one file at a time, in a fresh process per file.
The `mds` publish ([run 39843335598](https://github.com/Morrison-Lab/mds/actions/runs/39843335598)) died at a 12 GB heap in the single-process PDF pass.
Raising `deno-v8-options` only moves the cap on a 16 GB runner, and `formats` still runs one process over every page.

A caller lists its other formats in `formats` and the large one in `per-file-formats`:

```yaml
with:
  formats: 'html revealjs docx'
  per-file-formats: pdf
```

Why not a per-format whole-project pass for the large format:
without `--no-clean` it deletes the other formats' outputs.
A single-file render inside the project adds its output and touches nothing else.
`quarto-publish/render-per-file.py` finds the files with `quarto inspect` (falling back to the project's `render:` globs and each file's front matter where `quarto inspect` fails, as it does on includes written through a self-symlink), skips a file that does not declare the format, and fails the run if any file fails or no file matches.
Leaving `formats` empty renders every format in the normal pass, PDF included, so the large format is rendered twice.

Each pass of a `formats` list rewrites `sitemap.xml` and `llms.txt` with its own pages only,
so a site published with `formats: 'html revealjs docx'` had a site map of slide decks and an empty `llms.txt`
([#2875](https://github.com/Morrison-Lab/gha/issues/2875), measured on pds on 2026-12-25).
`render-site.sh` keeps each pass's copy of both files and joins them after the last pass
(`quarto-publish/per_file/merge_site_indexes.py`):
the site map lists every URL once, with its latest `lastmod`,
and `llms.txt` keeps the fullest copy's title and headings, plus any page another copy lists.
A `parallel-formats` publish still takes these files from the first format's job.

### Parallel publish (`parallel-formats`)

Decision (2026-11-29, [gha#1420](https://github.com/Morrison-Lab/gha/issues/1420)):
the formats of a large site render in parallel jobs instead of one after another.
The `mds` publish took 70 minutes on [run 46261435667](https://github.com/Morrison-Lab/mds/actions/runs/46261435667):
about 35 for `html revealjs docx` and 32 for 54 PDFs rendered one at a time.
With `parallel-formats: true`, a `plan` job lists one `build` job per entry of `formats`
and `per-file-shards` jobs (default 4) that deal out the `per-file-formats` files between them.
A `merge` job copies the parts into one site in the reverse of that order,
so where two parts hold the same path (`search.json`, `sitemap.xml`, a post-render index) the format listed first wins,
and `site_libs` is the union of every format's files.
So `html` must come first, and the plan job refuses a list that puts it later.
Every job restores the freeze cache,
and the `merge` job saves the union of every job's `_freeze`,
so a publish with a failed job saves none.
`incremental` and `incremental-cache` cannot be combined with it,
because their cache would hold one job's part of the site.
A per-file job dealt no file uploads nothing, which the merge allows.
Without the input, `build` runs once and keeps its name.

A format listed in both `formats` and `per-file-formats` renders only one file at a time
(Morrison-Lab/mds#964, 2026-12-04).
Under `parallel-formats` it keeps its own job in `formats`'s order, unsharded,
so each single-file render adds its page to the same `search.json` and `sitemap.xml`,
and `html` rendered this way still wins the merge.
The `mds` html pass needed it: one process over 72 pages grew to 12 GB,
because Quarto keeps memory for every page it executes,
so the publish failed once a change touched enough subfiles to re-execute 22 pages
([run 47392457390](https://github.com/Morrison-Lab/mds/actions/runs/47392457390)).

## Dependency graphs (`build-dependency-graph`)

`build-dependency-graph` is a composite action with no reusable workflow, like `preview/` and `open-sync-pr/`.
Callers use it as a step, `Morrison-Lab/gha/build-dependency-graph@v3`.
It builds the prerequisite graph of a Quarto notes site's definition and result divs and ships the script that draws each div's graph.
See [`build-dependency-graph/README.md`](build-dependency-graph/README.md).

## Content sync (`bump-submodule`, `sync-shared-fragments`, `sync-upstream`)

Three workflows keep a repo current with content that lives elsewhere, without
hand-bumping.
The first two are the two directions of sharing single-source-of-

truth content between a pair of repos; the third tracks an upstream a fork was
cut from.

- **`bump-submodule`** -- for the side that vendors the other repo as a git
  submodule. A scheduled run advances the submodule to its upstream HEAD and
  opens a PR when it moved. (Used by `UCD-SERG/lab-manual`, which carries
  `Morrison-Lab/ai-config` as `.ai-config`.)
- **`sync-shared-fragments`** -- for the side that can't add a submodule because
  the other repo already submodules *it* (a mutual submodule would recurse).
  Instead it vendors a pinned **copy** of the named files into a `dest-dir`,
  records the source repo and commit in a JSON manifest, and opens a PR when the
  copy changes. (Used by `Morrison-Lab/ai-config` to vendor the lab manual's
  authored fragments.) Don't hand-edit the vendored copies -- edit them upstream
  and let the workflow refresh them; a consumer-side drift check can assert the
  copy matches the pinned commit.
  A site that wants the lab's shared site files names a **bundle** instead of the files:
  a list in [`vendor-shared-files/bundles/`](vendor-shared-files/bundles/),
  so a file added to that list reaches every site that names it, with no edit in the site.
  Naming any bundle also keeps the site's copies of the lab's Quarto extensions current.
- **`sync-upstream`** -- for a fork that tracks the project it was cut from. A
  scheduled run merges the upstream branch into a fork-owned automation branch
  and opens a PR when the merge brings changes, so the fork's own changes are
  preserved and upstream's updates are reviewed before they land. On a clean
  merge the PR is mergeable; on a conflict it carries the conflict markers for
  manual resolution (or set `fail-on-conflict` to fail the run instead). (Used
  by `d-morrison/altdoc`, a fork of `etiennebacher/altdoc`.)

All three reuse the `open-sync-pr` composite, which commits staged changes to a
reused automation branch and opens or updates one PR (no-op when nothing
changed). Schedule and `workflow_dispatch` triggers live in the caller stubs.
Its `repository` input opens the PR in another repository,
for a caller that writes into a checkout of that repository (gha#2377).
For `bump-submodule`/`sync-shared-fragments`, scope each side to the *other*
repo's shared content (not its own pointer/manifest) so the two auto-PRs don't
ping-pong.

## Versioning

Releases are tagged `vX.Y.Z`; the `vX` major tag moves to the latest compatible
release.
`@v1` was frozen at the pre-`2.0.0` snapshot when the breaking
`quarto-publish` change cut `@v2`, so any capability pinned there has picked up
no fixes since -- including non-breaking ones, like `cleanup-pr-previews`'s
`compact-history` input, which does not exist at `@v1` at all.
`@v2` is frozen too: it last moved on 2026-11-11, and only `@v3` moves now
([gha#2367](https://github.com/Morrison-Lab/gha/issues/2367)).
The following workflows pin `@v3`, because `@v2` lacks inputs their stubs or reference pages show:
`altdoc-multiversion-docs.yml`,
`bump-dev-version.yml`,
`check-ai-tells.yml`,
`check-bibliography-dois.yml`,
`check-extra.yml`,
`check-formatting.yml`,
`check-junk-files.yml`,
`check-links.yml`,
`check-new-line-breaks.yml`,
`check-news.yml`,
`check-non-standard-chars.yml`,
`check-one-function-per-file.yml`,
`check-phi.yml`,
`check-secrets.yml`,
`check-typos.yml`,
`claude.yml`,
`claude-code-review.yml`,
`lint-changed-files.yml`,
`lint-changed-lines.yml`,
`lint-markdown.yml`,
`lint-qmd.yml`,
`lint-workflows.yml`,
`lint-yaml.yml`,
`opencode-code-review.yml`,
`preview.yml`,
`preview-deploy.yml`,
`quarto-publish.yml`,
`r-cmd-check.yml`,
`spellcheck.yml`,
`test-coverage.yml`,
and `version-check.yml`.
A caller that passes an input its tag lacks fails before any job starts.

Pin `claude-manage-project.yml` and `check-code-similarity.yml` to `@v2`:
they are too new to exist at the frozen `@v1` tag.
`check-dependency-updates.yml`, `check-duplicate-roxygen.yml`,
`check-informal-definitions.yml`, `check-literal-math-letters.yml`, `check-wikipedia-further-reading.yml`, `check-redundant-citations.yml`, `check-self-credits.yml`, `check-one-div-per-subfile.yml`, `check-geometric-figures.yml`, `check-heading-levels.yml`, `check-heading-titles.yml`, `check-result-titles.yml`, `check-title-references.yml`, `check-self-reference.yml`, `check-page-length.yml`, `check-heading-siblings.yml`, `check-figure-placement.yml`, `check-div-ids.yml`, `check-code-messages.yml`, `check-multipart-exercises.yml`, `check-rubric-checklists.yml`, `check-python-qmd-chunks.yml`, `check-single-ask-parts.yml`, `check-split-solutions.yml`, `check-restated-results.yml`, `check-results-in-remarks.yml`, `check-result-definition-links.yml`, `check-corollary-sources.yml`, `check-definition-expectation.yml`, `check-extracted-lemmas.yml`, `check-definition-equations.yml`, `check-hybrid-sentences.yml`, `check-joined-clauses.yml`, `check-back-references.yml`, `check-inline-examples.yml`, `check-equation-runs.yml`, `check-hardcoded-values.yml`, `check-nested-resource-callouts.yml`, `check-format-output-files.yml`, `check-def-title-synonyms.yml`, `check-def-wiktionary.yml`, `check-bare-yes-no.yml`, `check-code-fold.yml`, `check-base-r-tabs.yml`, `check-serial-comma.yml`, `check-exercise-background.yml`, `check-exercise-question-paragraph.yml`, `check-removed-content.yml`, `check-source-credits.yml`, `check-exercise-ends-with-task.yml`, `check-key-equations-displayed.yml`, `check-note-sheet-rows.yml`, `check-definite-antecedents.yml`, `check-iterate-subscripts.yml`, `check-ball-neighborhoods.yml`, `check-index-parens.yml`, `check-number-sets.yml`, `check-raw-operatorname.yml`, `check-coef-subscripts.yml`, `check-cdf-steps.yml`, `check-nav-sync.yml`, `check-errata-label.yml`, `check-bare-mid.yml`, `check-recall-links.yml`, `check-undefined-notation.yml`, `check-mixed-macro-forms.yml`, `check-prose-symbols.yml`, `check-precedence-parens.yml`, `check-double-inequalities.yml`, `check-prose-math-relations.yml`, `check-r-head.yml`, `check-language-suffix-names.yml`, `check-term-links.yml`, `check-paired-file-change.yml`, `annotation-gate.yml`, `annotation-gate-run.yml`, `check-local-macros.yml`, `check-fform-paren.yml`, `check-macro-expansions.yml`, `check-dependency-graph.yml`, `check-write-idiom.yml`, `check-avoided-words.yml`, `check-proof-statements.yml`, `check-gradient-lhs.yml`, `check-caller-permissions.yml`, `check-exm-figures.yml`, `check-lab-exposition.yml`, `check-lab-method.yml`, `check-contour-3d.yml`, `check-static-figures.yml`, `check-function-graphs.yml`, `check-axis-titles.yml`, `check-visualization-figures.yml`, `check-tree-lists.yml`, `check-outtakes-duplicates.yml`, `check-duplicate-definitions.yml`, `check-search-shortcut.yml`, `check-self-contained-captions.yml`, `check-def-commentary.yml`, `check-unexplained-contrasts.yml`, `check-unexplained-choices.yml`, `check-solution-citations.yml`, `check-exercise-before-result.yml`, `check-pr-size.yml`, `check-pr-concerns.yml`, `check-tautological-equations.yml`, `check-double-transposes.yml`, `check-citation-authors.yml`, `check-swallowed-citations.yml`, `check-link-citations.yml`, `check-citation-locators.yml`, `check-chunk-options.yml`, `check-ojs-blocks.yml`, `check-python-requires.yml`, `check-notes-name-links.yml`, `check-crossref-targets.yml`, `check-deleted-files.yml`, `check-synced-files.yml`, `check-quoted-titles.yml`, `check-list-markers.yml`, `check-example-placement.yml`, `check-table-captions.yml`, `check-nested-python-calls.yml`, `check-legend-position.yml`, `check-simulated-data.yml`, `check-page-figures.yml`, `check-citation-placement.yml`, `check-template-identity.yml`, `check-generated-files.yml`, `check-lone-subfloats.yml`, `check-stub-sections.yml`, `check-bitmap-figures.yml`, `check-equation-labels.yml`, `check-figure-alt-text.yml`, `check-figure-keys.yml`, `check-silent-chunks.yml`, `check-step-reasons.yml`, `check-one-repo-only.yml`, `check-page-prefixed-links.yml`, `check-stranded-transitions.yml`, `check-forward-crossrefs.yml`, `check-submodule-includes.yml`, `check-orphaned-submodules.yml`, `check-sources-record.yml`, `check-csv-width.yml`, `check-answer-space.yml`, `check-derivations.yml`, `check-slide-overflow.yml`, `check-pdf-margins.yml`, `check-accessibility.yml`, `content-checks.yml`, `cancel-superseded.yml`, `pkgdown.yml`,
`check-math-definitions.yml`,
`check-merge-drops.yml`, `check-orphaned-images.yml`,
`check-python-package.yml`, `check-cross-site-links.yml`, `check-quarto-book.yml`,
`check-quarto-links.yml`,
`check-source-overlap.yml`,
`check-quarto-manuscript.yml`, `check-quarto-prose.yml`, `check-quarto-website.yml`,
`check-r-package.yml`, `check-repo-hygiene.yml`,
`check-typed-output.yml`,
`check-equation-renders.yml`,
`cleanup-pr-previews.yml`,
`opposition-research.yml`, `pr-ci-watchdog.yml`,
`report-main-failure.yml`, `triage-backlog.yml`,
`student-qmd.yml`, `summary.yml`, `test-tools.yml`, `update-quarto-extensions.yml`,
`update-snapshots.yml`, and the action-only `landing-page`
only ever shipped at `@v3` (or moved to `@v3` for `check-equation-renders.yml`, `cleanup-pr-previews.yml`, `summary.yml`,
`sync-shared-fragments.yml`, and
`update-snapshots.yml`).
`quarto-publish.yml` additionally has a genuine

behavioral fork: `@v1` deploys via the GitHub Actions Pages artifact, while
`@v2` and later deploy to the `gh-pages` branch instead -- required alongside the
PR-preview family (`preview.yml` / `preview-deploy.yml`), since Pages can only
have one Source.
`request-dependabot-review.yml` only ever shipped at `@v2` too (it postdates
the freeze -- see [gha#252](https://github.com/Morrison-Lab/gha/issues/252)), as
does `sync-upstream.yml` (added after the freeze -- see
[gha#254](https://github.com/Morrison-Lab/gha/issues/254)) and
`report-failure.yml` (added after the freeze -- see
[gha#325](https://github.com/Morrison-Lab/gha/issues/325)).
`bump-dev-version.yml` postdates the freeze too (added
in [gha#388](https://github.com/Morrison-Lab/gha/issues/388)); pin to
`@v3`.
`small-model-agent.yml` postdates the freeze too
(added in [gha#436](https://github.com/Morrison-Lab/gha/issues/436));
pin to `@v2`.
`gemini.yml`, `gemini-code-review.yml`, `antigravity-code-review.yml`, and
`ai-code-review.yml` likewise only ever shipped at `@v2`, having been added
well after the freeze -- see
[gha#357](https://github.com/Morrison-Lab/gha/pull/357).
`cursor-code-review.yml` postdates the freeze too (added in
[gha#510](https://github.com/Morrison-Lab/gha/issues/510)); pin to `@v2`.
`bump-submodule.yml` and `sync-shared-fragments.yml` were
audited in the same pass and found unchanged since the freeze, so `@v1`
remains current for them.
See [`CHANGELOG.md`](CHANGELOG.md) for
what changes as a major tag moves and for any breaking-change migration steps.

### Advancing a major tag

A major tag no longer slides automatically on every push to `main` -- merging a
change does not, by itself, change what any consumer pinned to `@v1`/`@v2`
picks up next. Advancing the tag is a deliberate, manual step, so a change can
be tried out before every consumer has to deal with it:

1. Merge the change to `main`.
2. Optionally, validate it against one or a few consumer repos first: point a
   consumer's `uses:` line at `@main`, at a specific commit SHA, or temporarily
   at a feature branch of this repo, then let that consumer's own CI run
   against the unreleased change.
3. Once you're confident, advance the shared major tag to `main`'s current tip
   -- either by running
   [`slide-major-tag.yml`](.github/workflows/slide-major-tag.yml) via
   `workflow_dispatch` (Actions tab → "Slide major-version tag" → Run workflow,
   from `main`), or with `git tag -f`/`git push --force` directly (the
   `ai-config` repo's `slide-tag` skill automates this). Every consumer pinned
   to that tag picks up the change the next time its CI runs.

**A brand-new capability's own PR merging to `main` does not make it usable
at `@v2` yet.** If a consumer repo's PR needs to reference
`Morrison-Lab/gha/.github/workflows/<new-workflow>.yml@v2` right after that
workflow's own PR merged here, check whether `@v2` has actually been
advanced past that merge first (`git log -1 refs/tags/v2` vs. `main`) --- a
consumer referencing `@v2` before the slide gets a workflow-not-found error,
not a stale-but-working reference. ([gha#300](https://github.com/Morrison-Lab/gha/pull/300)/[ai-config#703](https://github.com/Morrison-Lab/ai-config/pull/703), 2026-07-25:
`check-new-line-breaks` merged here, but `@v2` was still 11 commits behind;
the tag had to be slid via step 3 above before ai-config's own migration PR
could actually resolve it.)

**Tag drift staleness signal.**
To prevent the manual slide step from going unnoticed when `main` moves
ahead of the major tag, a tag drift check (`check-tag-drift`) runs as part of
CI to surface when `main` has unreleased commits ahead of the active major
tag (e.g. `v2`).
It emits a GitHub Actions notice and job summary pointing to
[`slide-major-tag.yml`](.github/workflows/slide-major-tag.yml) whenever tag
advancement is pending.

Changelog entries are added as fragment files under
[`changelog.d/`](changelog.d) (one per PR, so parallel PRs never conflict on the
shared changelog) and collated into `CHANGELOG.md` at release time -- see
[`changelog.d/README.md`](changelog.d/README.md).

### Pinning third-party actions

Every **third-party** action is pinned to a full commit SHA, with the
human-readable version in a trailing comment, e.g.:

```yaml
uses: actions/checkout@9c091bb21b7c1c1d1991bb908d89e4e9dddfe3e0  # v7.0.0
```

This is GitHub's [recommended hardening posture](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#using-third-party-actions):
a SHA is immutable, so a re-pointed tag or a compromised upstream can't silently
change what runs -- which matters here because jobs like the preview deploy run
with `contents: write` + `pull-requests: write`. [`.github/dependabot.yml`](.github/dependabot.yml)
bumps these pins as upstreams publish releases, so they stay current instead of
freezing.
When adding a new third-party action, pin it the same way.

First-party `Morrison-Lab/gha/*` self-references and most [`examples/`](examples/)
templates intentionally track the moving major tag (currently `@v1`, except
`request-dependabot-review.yml`,
`sync-upstream.yml`,
`report-failure.yml`, `gemini.yml`, `gemini-code-review.yml`,
`antigravity-code-review.yml`, `cursor-code-review.yml`, `ai-code-review.yml`,
`small-model-agent.yml`,
`claude-manage-project.yml`, and
`check-code-similarity.yml` at `@v2`, and
`altdoc-multiversion-docs.yml`,
`bump-dev-version.yml`,
`check-ai-tells.yml`,
`check-bibliography-dois.yml`,
`check-extra.yml`,
`check-formatting.yml`,
`check-junk-files.yml`,
`check-links.yml`,
`check-new-line-breaks.yml`,
`check-news.yml`,
`check-non-standard-chars.yml`,
`check-one-function-per-file.yml`,
`check-phi.yml`,
`check-secrets.yml`,
`check-typos.yml`,
`claude.yml`,
`claude-code-review.yml`,
`lint-changed-files.yml`,
`lint-changed-lines.yml`,
`lint-markdown.yml`,
`lint-qmd.yml`,
`lint-workflows.yml`,
`lint-yaml.yml`,
`opencode-code-review.yml`,
`preview.yml`,
`preview-deploy.yml`,
`quarto-publish.yml`,
`r-cmd-check.yml`,
`spellcheck.yml`,
`test-coverage.yml`,
`version-check.yml`,
`check-dependency-updates.yml`, `check-duplicate-roxygen.yml`,
`check-informal-definitions.yml`, `check-literal-math-letters.yml`, `check-wikipedia-further-reading.yml`, `check-redundant-citations.yml`, `check-self-credits.yml`, `check-one-div-per-subfile.yml`, `check-geometric-figures.yml`, `check-heading-levels.yml`, `check-heading-titles.yml`, `check-result-titles.yml`, `check-title-references.yml`, `check-self-reference.yml`, `check-page-length.yml`, `check-heading-siblings.yml`, `check-figure-placement.yml`, `check-div-ids.yml`, `check-code-messages.yml`, `check-multipart-exercises.yml`, `check-rubric-checklists.yml`, `check-python-qmd-chunks.yml`, `check-single-ask-parts.yml`, `check-split-solutions.yml`, `check-restated-results.yml`, `check-results-in-remarks.yml`, `check-result-definition-links.yml`, `check-corollary-sources.yml`, `check-definition-expectation.yml`, `check-extracted-lemmas.yml`, `check-definition-equations.yml`, `check-hybrid-sentences.yml`, `check-joined-clauses.yml`, `check-back-references.yml`, `check-inline-examples.yml`, `check-equation-runs.yml`, `check-hardcoded-values.yml`, `check-nested-resource-callouts.yml`, `check-format-output-files.yml`, `check-def-title-synonyms.yml`, `check-def-wiktionary.yml`, `check-bare-yes-no.yml`, `check-code-fold.yml`, `check-base-r-tabs.yml`, `check-serial-comma.yml`, `check-exercise-background.yml`, `check-exercise-question-paragraph.yml`, `check-removed-content.yml`, `check-source-credits.yml`, `check-exercise-ends-with-task.yml`, `check-key-equations-displayed.yml`, `check-note-sheet-rows.yml`, `check-definite-antecedents.yml`, `check-iterate-subscripts.yml`, `check-ball-neighborhoods.yml`, `check-index-parens.yml`, `check-number-sets.yml`, `check-raw-operatorname.yml`, `check-coef-subscripts.yml`, `check-cdf-steps.yml`, `check-nav-sync.yml`, `check-errata-label.yml`, `check-bare-mid.yml`, `check-recall-links.yml`, `check-undefined-notation.yml`, `check-mixed-macro-forms.yml`, `check-prose-symbols.yml`, `check-precedence-parens.yml`, `check-double-inequalities.yml`, `check-prose-math-relations.yml`, `check-r-head.yml`, `check-language-suffix-names.yml`, `check-term-links.yml`, `check-paired-file-change.yml`, `annotation-gate.yml`, `annotation-gate-run.yml`, `check-local-macros.yml`, `check-fform-paren.yml`, `check-macro-expansions.yml`, `check-dependency-graph.yml`, `check-write-idiom.yml`, `check-avoided-words.yml`, `check-proof-statements.yml`, `check-gradient-lhs.yml`, `check-caller-permissions.yml`, `check-exm-figures.yml`, `check-lab-exposition.yml`, `check-lab-method.yml`, `check-contour-3d.yml`, `check-static-figures.yml`, `check-function-graphs.yml`, `check-axis-titles.yml`, `check-visualization-figures.yml`, `check-tree-lists.yml`, `check-outtakes-duplicates.yml`, `check-duplicate-definitions.yml`, `check-search-shortcut.yml`, `check-self-contained-captions.yml`, `check-def-commentary.yml`, `check-unexplained-contrasts.yml`, `check-unexplained-choices.yml`, `check-solution-citations.yml`, `check-exercise-before-result.yml`, `check-pr-size.yml`, `check-pr-concerns.yml`, `check-tautological-equations.yml`, `check-double-transposes.yml`, `check-citation-authors.yml`, `check-swallowed-citations.yml`, `check-link-citations.yml`, `check-citation-locators.yml`, `check-chunk-options.yml`, `check-ojs-blocks.yml`, `check-python-requires.yml`, `check-notes-name-links.yml`, `check-crossref-targets.yml`, `check-deleted-files.yml`, `check-synced-files.yml`, `check-quoted-titles.yml`, `check-list-markers.yml`, `check-example-placement.yml`, `check-table-captions.yml`, `check-nested-python-calls.yml`, `check-legend-position.yml`, `check-simulated-data.yml`, `check-page-figures.yml`, `check-citation-placement.yml`, `check-template-identity.yml`, `check-generated-files.yml`, `check-lone-subfloats.yml`, `check-stub-sections.yml`, `check-bitmap-figures.yml`, `check-equation-labels.yml`, `check-figure-alt-text.yml`, `check-figure-keys.yml`, `check-silent-chunks.yml`, `check-step-reasons.yml`, `check-one-repo-only.yml`, `check-page-prefixed-links.yml`, `check-stranded-transitions.yml`, `check-forward-crossrefs.yml`, `check-submodule-includes.yml`, `check-orphaned-submodules.yml`, `check-sources-record.yml`, `check-csv-width.yml`, `check-answer-space.yml`, `check-derivations.yml`, `check-slide-overflow.yml`, `check-pdf-margins.yml`, `check-accessibility.yml`, `content-checks.yml`, `cancel-superseded.yml`, `pkgdown.yml`,
`check-math-definitions.yml`,
`check-merge-drops.yml`, `check-orphaned-images.yml`,
`check-python-package.yml`, `check-cross-site-links.yml`, `check-quarto-book.yml`,
`check-quarto-links.yml`,
`check-source-overlap.yml`,
`check-quarto-manuscript.yml`, `check-quarto-prose.yml`, `check-quarto-website.yml`,
`check-r-package.yml`, `check-repo-hygiene.yml`,
`check-typed-output.yml`,
`check-equation-renders.yml`,
`cleanup-pr-previews.yml`,
`opposition-research.yml`, `pr-ci-watchdog.yml`,
`report-main-failure.yml`, `triage-backlog.yml`,
`sync-shared-fragments.yml`,
`student-qmd.yml`, `summary.yml`, `test-tools.yml`, `update-quarto-extensions.yml`, and
`update-snapshots.yml` at `@v3` -- see the
Versioning section above), and so are **not** SHA-pinned.

### Job timeouts

Every job that runs steps sets `timeout-minutes`, so a hung step fails in
minutes instead of occupying a runner until GitHub's six-hour default expires.
The values are deliberately generous -- roughly 10 minutes for gate and
dispatch jobs, 20 for checks and lints, 45 for builds and deploys, 60 for the
agent workflows -- because the goal is catching a hang, not budgeting a normal
run.

A job that calls a reusable workflow cannot set `timeout-minutes` itself
(GitHub rejects the key on a `uses:` job), so such a job inherits whatever
timeout the called workflow's own job declares.
`altdoc-multiversion-docs.yml`, `r-cmd-check.yml`,
`check-code-similarity.yml`, `claude.yml`, and `claude-code-review.yml`
additionally expose their timeouts as a `workflow_call` input,
which is the pattern to follow if a consumer ever needs to raise one.
`r-cmd-check.yml` defaults to 90 minutes
(an `R CMD check` matrix hang ceiling, not a budget).

### Widening permissions is a breaking change

A reusable workflow's job-level `permissions:` block is part of its caller
contract: a nested job cannot request more than the caller grants, so adding
a permission -- even a `read` -- fails every caller written against the old
contract at **parse time** (`Invalid workflow file`), with no API-visible
diagnostic (a `startup_failure` run exposes no jobs, logs, or annotations;
the error text appears only on the run page in the UI).
[gha#685](https://github.com/Morrison-Lab/gha/issues/685) measured this when
[gha#638](https://github.com/Morrison-Lab/gha/pull/638) added `issues: read`
to `ai-code-review.yml` and the `v2` slide delivered it: every consumer run
concluded `startup_failure` until the caller-side grant landed.
The exception is a key another job of the same workflow already requests:
every working caller grants it already, so a job may take it up to that level,
and `audit_callee_permissions.py` allows it
([gha#1365](https://github.com/Morrison-Lab/gha/issues/1365)).
So treat a `permissions:` widening like any other breaking change: prefer a
major-version bump; where a bump is disproportionate, find the callers and PR
the caller-side grant **before** sliding the tag, and name the required caller
edit in the change's changelog fragment.
Find them with the per-workflow code searches that
[`REVDEPS.md`](REVDEPS.md) documents, not by reading its consumer table:
that table is hand-maintained, and so is the owner list beside it.
Measured 2026-09-07, the owner list this change replaces returned 10 of the
18 repositories pinning `claude-code-review.yml@v2`, missing all 8 under
owners nobody had added.
Its names last changed 2026-06-18, so it had been wrong for as long as
nobody looked.
Run the unscoped search too and union the results, and treat any count as a
floor: a push to a caller's file can drop it out of the code-search index
until it is reindexed, so even a long-standing caller can be missing from
either form with nothing saying so.

## Reverse dependencies

[`REVDEPS.md`](REVDEPS.md) tracks repos that call these workflows, so consumers
can be notified before a breaking change. If your repo uses `gha`, please add
it there.

## Notes for private consumers

Reusable workflows in this public repo are callable from public repos
automatically. A **private** consumer must allow access to this repo under
*Settings → Actions → General → Access* before it can call these workflows.

## Scope

This started as the pilot set (the byte-identical / near-identical workflow
families) plus the PR-preview/publish family.
Additional families
(pr-commands) may be added later.
