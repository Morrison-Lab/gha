# Notes: `check-submodule-includes`

## Design

- `check-submodule-includes/` (Python, stdlib only, gha#2404) flags an `include` shortcode on a line a PR adds whose path resolves into a git submodule other than those in `allow-submodules` (default `latex-macros`), because the lab's notes sites link to each other's content with `@mcs:` references rather than include another site's `_subfiles/`.
  It reads the submodule paths from `.gitmodules`, so no submodule needs to be checked out.
  A path is resolved from the root when it starts with `/`, and otherwise from the including file's directory and each directory above it, since a nested include resolves against the top-level page.
  A path that escapes the repository resolves nowhere.
  A shortcode in a fence or an HTML comment still counts, since Quarto expands it there.
  An escaped shortcode does not count.
  Measured 2026-12-11 with `whole-tree: true`: no hits in mcs, ifp, dsc, afl, dsa, csci201, or qwt at their current `main`.
  The trees of ifp and dsc from before ifp#29 and dsc#18 had 10 hits each.
  It takes the diff model of `check-equation-labels`, where moved lines are exempt and a missing base skips rather than falling back.
  It blocks by default (`fail: true`).
  It takes its git and file helpers from `check-common/diffscope.py`, so keep `check-common` beside it.
  The allow comment needs a reason, on the shortcode's line or the line before: `<!-- check-submodule-includes: allow: <reason> -->`.
  By default (`orphans: true`, `orphan_subfiles.py`), it also warns about a `_subfiles` file that no page includes when the PR edits it or removes its include.
  A path that holds "outtake" is exempt, since a site keeps those files on purpose.
  Measured 2026-12-28 with `whole-tree: true`, without the outtakes: 32 leftover files in lds (31 of them in its glossary folder), 9 in rme, 5 in vcods, 4 in mds, 3 in lads, and none in pds, sds, psc, psw, acc, cie, dds, data571, itds, pdv, or ifp.
  Its env vars use the `CSI_` prefix.

## Tests

`check-submodule-includes/tests/test_check_submodule_includes.py` is a pytest suite over
path resolution (root, relative, from a parent directory, and escaping the repository),
the flagged forms (a relative path, a quoted path, a nested include, a shortcode in a fence),
the clean ones (the repository's own subfile, an allowed submodule, a name that only starts like a submodule, an escaped shortcode),
the allow comment with its required reason,
diff scoping in throwaway git repos with a `.gitmodules` file, the skip,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `submodule-includes` job in `_selftest-content-checks.yml`,
which writes a `.gitmodules` naming a submodule, since this repository has none,
then makes real `uses: ./check-submodule-includes` calls over this repository and a staged page.
