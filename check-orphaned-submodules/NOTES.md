# Notes: `check-orphaned-submodules`

## Design

- `check-orphaned-submodules/` (Python, stdlib only, gha#2671) fails when the index holds a submodule (mode 160000) whose path has no entry with a `url` in `.gitmodules`.
  It reads the index, both for the submodules and for `.gitmodules`, so it needs no submodule checked out.
  It is whole-tree like `check-junk-files`, since an old orphan stops a checkout as much as a new one.
  It takes its annotation escaping from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its env vars use the `ORPHSUB_` prefix.

## Tests

`check-orphaned-submodules/tests/test_check_orphaned_submodules.py` is a pytest suite over
throwaway git repositories whose submodules are recorded with `git update-index --cacheinfo`, so nothing is cloned.
CI runs it in the `orphaned-submodules` job in `_selftest.yml`,
which then makes real `uses: ./check-orphaned-submodules` calls before and after recording an orphan.
