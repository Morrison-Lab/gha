# Notes: `check-definition-equations`

## Design

- `check-definition-equations/` (Python, stdlib only) takes its git, diff, and file helpers from `check-common/diffscope.py` (gha#1856) and its diff arguments from `check-write-idiom`'s engine, so keep both directories beside it.
  Its `prose-only` rule (gha#2346) warns about a definition with no display equation, and never blocks unless a caller sets `prose-only: fail`.
  Its `category` rule (gha#3185) works the same way, for a definition that says what its term does and never names the category of the term.
  It lives here and not in a check of its own because it reads the same divs and shares their diff scoping, so every caller of this check gets it.
  Its word lists were tuned on every notes site's `main`: a verb that is also a plural noun counts only with an object after it.
  Its `second-name` rule (gha#3348) warns about a defining equation whose right side is only another symbol.
  `second_name.py` decides that from the LaTeX alone and reads no macro file, so an operator macro has to be in its `OPERATORS` list.
  The list matters only for a macro with no argument, or with one that the left side shows too.
  A function at an argument that the left side does not show, as in `\fitted_i \eqdef \predvalf{x_i}`, passes:
  gha#3348 asked to report it, but that definition says where to evaluate the function.
  Measured 2026-12-31 with `whole-tree: true` on psw, lds, pds, sds, mds, lads, mcs, vcods, itds, dds, and dsc: 7 of 2,100 definitions.
  It re-exports `_run_git`, `_read_lines`, `_split_list`, and `_env_flag` for `check-definition-expectation`, `check-results-in-remarks`, and `check-result-definition-links`, which load it as their base, until each moves onto the module directly.
  `check-def-title-synonyms` also loads it, for `visible_lines`, `DIV_RE`, `def_ident`, `displays`, `outside_displays`, and `DEFINER_RE`.
- `visible_lines` hides code fences and comments, and it treats a fence or `<!--` that nothing closes as text, as Pandoc does.
- A definition div that nothing closes runs to the end of the file, since the Pandoc in Quarto closes it there and prints only a warning.
  Inside a list item, Pandoc closes it with the item, which this check does not follow.
- `\[...\]` is not a display here: Quarto's Markdown reads `\[` as a literal bracket.
- Two rows of one `\ba ... \ea`, `align`, or `gather`, each with a plain `=`, are flagged as a chain (gha#1347).
  They are two equations rather than a chain, but a definition shows one equation, so the finding stands.
- The rule on unreported `def-lhs-ok` comments (gha#3252) looks for that word alone in the pull request's description,
  since no pattern can judge the reason.
  A mention inside an HTML comment never counts, even in a code block that GitHub shows,
  because one accepted form needs no reading of the description's Markdown.
  It follows `fail` rather than a level of its own, because one line in the description clears it.
  It reads a definition div and any line with a `|`, which covers each table row without finding the table first.
  It compares comments, not lines, with what the diff removed, so an edit beside an exemption is not a new one.
  It reads the line where a comment opens, so a new reason on a later line of the same comment passes:
  that exemption is not new.
  An exemption that moves to another definition with the same reason therefore passes.
  So does a new one whose exact text the same diff deletes from prose or a code example,
  since the deleted side is read as lines, without its divs.
  An empty description turns the rule off.
  A caller of the composite that passes no `pr-body` sends the same empty string,
  and the rule must not fail a caller for an input it has not adopted.
- The table rule reads pipe tables only, and only cells that are one formula,
  because a cell of prose that mentions an expression defines nothing with it.
  A row whose other cells include one that is only math passes: a "Symbol" column gives the left-hand side.
