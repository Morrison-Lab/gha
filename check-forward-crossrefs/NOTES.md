# Notes: `check-forward-crossrefs`

## Design

- `check-forward-crossrefs/` (Python with PyYAML, gha#2453, from Ezra's questions of 2026-12-14 about moving content between Morrison-Lab/lds pages) reads each page that `_quarto-website.yml`'s sidebar lists, in order, with includes expanded, and flags a use of content the reader has not reached yet.
  The three kinds are an exercise, example, solution, definition, or result div citing a label defined further down its page, outside that div; an `@id` citation of, or link to, a label first defined on a later page; and a plain mention of a term (two or more words by default) whose definition div is later.
  With `later-sites` set, a link to a site later in the course sequence is a fourth kind, outside reading boxes, video boxes, and sections headed as further reading (gha#2561).
  A link to another lab site's label below a div of the same page that defines the same id is reported too, since the two definitions can differ (gha#3034).
  It passes when that div links to the other site's label (a restatement), in further reading, in a paragraph that speaks of the other site's "notes", and when it leads to this site itself, which math links to by full address.
  Counting definitions on earlier pages as well gave 334 findings in lds, most of them links to a prerequisite site, so only the same page counts.
  That gave 5 findings in lds (2026-12-27).
  It loads `check-term-links` by path for its masking and term matching, and `build-dependency-graph` by path for `sidebar_pages` and `expand_traced`, which keeps each expanded line's source line and the include lines that brought it in, so keep those directories and `check-common` beside it.
  It reads the site at HEAD and at the merge base (the base tree read by `check-common/basetree.py` with `git ls-tree` and `git cat-file`, since `git archive` drops `export-ignore` paths, with each submodule linked to the checkout's copy, so a submodule bump is not seen) and reports the HEAD findings the base lacks, matched by kind, use-line text, and label or term rather than by line number or path.
  So a moved or deleted line or include, a term renamed inside its definition, and a sidebar reorder are reported when they create a forward reference the base lacked, and renaming a file alone is not.
  With no base a diff-scoped run skips rather than falling back.
  The bundle runs it (gha#2473); there a repository with no sidebar gets a log line, not a warning.
  Its script clones `prior-repos` itself, through `check-common/priorsites.py`.
  Measured 2026-12-14 with `whole-tree: true`: 822 findings in lds, 117 in mds, 43 in pds, 159 in sds, and 17 in psw, many of them deliberate previews, so it is warn-only by default (`fail: false`).
  The allow comment needs a reason, on the use's line: `<!-- check-forward-crossrefs: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CFX_` prefix.
