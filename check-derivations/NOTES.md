# Notes: `check-derivations`

## Design

- `check-derivations/` (Python with SymPy, PyYAML, and NumPy, moved from Morrison-Lab/lds, lds#3523) checks each step of a displayed derivation that a `<subfile>.derivations.yml` sidecar names: it must follow from the line before by the rules its justification names, and every line must be true under the simulated model of `simulate_derivations.py`.
  It is whole-tree, not diff-scoped, because a sidecar names its displays and a change to a rule in `derivations/` can break a step no diff touches.
  The bundled notation and rules are in `derivations/`, and a caller merges its own over them with `notation`.
  The action pins the three packages and installs them in a virtual environment under `$RUNNER_TEMP`, since a self-hosted runner's `python3` may refuse a system-wide `pip install`.
  Its tests copy a real lds proof and pin each defect class the lds reviews found, so keep them when changing the parser or the normalizations.
  A path named in `paths` with no sidecar, or a missing `notation` file, exits 2 whatever `fail` says.
  A step that needs a `definition: true` rule must cite it as "definition of X", link one of its anchors, and write its glyphs (lds#3581);
  a sidecar's `definition-exempt` list holds older steps, and an old checker ignores that key, so a caller adds the list before the tag slides.
  Its env vars use the `CDV_` prefix.
