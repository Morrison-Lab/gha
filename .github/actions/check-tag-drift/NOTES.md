# Notes: `.github/actions/check-tag-drift`

## Design

- `.github/actions/check-tag-drift/` -- composite action wrapping
  `check-tag-drift.sh` (which sources shared `resolve-major-tag.sh`, also used by
  `slide-major-tag.yml`) via `github.action_path`, deriving the active major tag from the
  latest semver release tag (`vX.Y.Z`) and emitting a GitHub Actions notice and job summary when
  `main` has unreleased commits ahead of the major tag (gha#309).

## Tests

`.github/workflows/scripts/tests/run-resolve-major-tag-tests.sh` exercises
`resolve-major-tag.sh` (see Design above) offline against throwaway git repos;
`.github/workflows/scripts/tests/run-check-tag-drift-tests.sh` exercises
`check-tag-drift.sh` (see Design above) offline against throwaway git repos,
asserting zero-drift, N-commit-drift, no-semver-tag, and missing-major-tag behavior;
CI runs both in the `tag-drift` job of `_selftest.yml`.
