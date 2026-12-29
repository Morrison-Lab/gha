# Notes: `check-synced-files`

## Design

- `check-synced-files/` (Python, stdlib only, from ai-config#6964) fails when a change edits or deletes a file that `vendor-shared-files` copied into the repository.
- The sync's manifest records each copy's `sha256`, so the check compares each file with its own record.
  A sync's pull request updates both together and passes, so the check needs no list of bot names, branches, or labels.
- It trusts the record: a change that edits a copy by hand and types the new hash into the manifest passes.
  Catching that would take a download of the source, and the next sync overwrites the edit anyway.
- It is diff-scoped: it compares the records whose file the change touches, or every record when the change edits the manifest.
  `git diff --no-renames` lists a moved copy's old path, so a move counts as a deletion.
- A deleted copy fails only while the manifest still lists it, since a caller's `dest-files` brings such a file back at the next sync.
- An extension that is not in the manifest is not checked, because `quarto update` still maintains it.
- With no manifest, no `base-ref`, or a merge base git cannot read, it skips, so the content-checks bundle can run it everywhere.
- Its env vars use the `SYNCED_FILES_` prefix.

## Measured

On 2026-12-29, all 406 copies in the 19 lab repositories that have a manifest matched their record on `main`, so the check starts with no backlog.

Run over the `main` history of 12 of them since 2026-10-01, it flags two pull requests that made the same edit to the theme picker by hand, one in each site (mcs#124, sds#581),
and a later one that changed mcs's manifest while those two copies still differed (mcs#205).

## Tests

`check-synced-files/tests/test_check_synced_files.py` is a pytest suite.
It covers:

- an edited copy, committed or not;
- a deleted or moved copy, with and without its record;
- a sync that updates a file and its record;
- an old mismatch that the change does not reach;
- the skips, `paths-ignore`, `manifest`, and `fail: false`;
- the defaults of the script, `action.yml`, and the reusable workflow;
- the manifest keys that `vendor_shared_files.py` writes.

CI runs it in the `synced-files` job in `_selftest-content-checks-2.yml`, followed by real `uses: ./check-synced-files` calls on an edited fixture.
