# Notes: `make-lab-stubs`

## Design

- The stubs are written again before every render, and no site commits them, so a stub cannot fall behind its page.
- The script reads only the `_exr-` subfiles that a lab page includes.
  It never reads a solution to remove it, so a change in how solutions are marked cannot put one in a stub.
  The one use of a solution is its R code, which runs in case a later exercise's inline R needs its result.
- A sync copies the scripts into a site, and sites do not call an action, because the stubs must also exist in a render on an author's computer.
- `math_macros.py` is a module of its own so that a site can use its macro reader in other scripts.
- The `lab-stubs` bundle leaves out `build_dependency_graph.py`, which the `dependency-graph` bundle already copies to the same place.
  A site without it gets a message that names the missing bundle, and only when an exercise links another site.

## What the tests pin

- No line of a solution's code reaches a stub.
- Inline R gives the value that the page shows, and a failing expression stops the build.
- Every link in a stub is a full address.
- The math holds no shared macro and no `$` inside a math span.

The selftest job installs R and knitr, and fails if a test skips itself.
Without that, the tests that need knitr would pass unseen on a runner that lacks it.
