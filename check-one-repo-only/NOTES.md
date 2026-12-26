# Notes: `check-one-repo-only`

## Design

- `check-one-repo-only/` (Python, stdlib only, ai-config#7498) flags what a pull request puts in one repository only although others need it.
  It came from pds#707 (Ezra, 2026-12-25 Pacific time): the rule to link by id alone, and the check for it, were in lds only, so pds repeated the mistake a month later.
- The rules are in ai-config's `scripts/lib/one_repo.py`, because the agents' hooks run them offline.
  A copy here would drift, so the script downloads that file at run time.
  A change to the rules therefore reaches every caller when it merges to ai-config's `main`, with no tag slide.
- The downloaded script runs with only the few variables in `KEPT_ENV` set, so the job's tokens are not in its environment.
  It is still our own code with the job's rights, as every bundled check is: the checkout keeps a read-only token in the git config.
  The branch is fixed, since an input naming one could point the download at another repository.
- A failed download fails the check.
  A pass that checked nothing would hide the gap this check exists to close.
- It blocks by default, since it reads only what the pull request adds and `repo-only: <why>` passes a judgment call.
- It has no `whole-tree` input, because old one-repository rules are filed as issues instead (gha#2931, ai-config#7501).
- Measured 2026-12-25 over the last 100 commits on `main` of each of lds, mds, pds, sds, and mlg: 6 of 500 commits reported, 3 in lds, 2 in mlg, and 1 in pds.
  Five added something other repositories could use.
  The sixth is a passage on what mlg itself holds, which `repo-only:` passes.
- Its env vars use the `COR_` prefix.

## Tests

`check-one-repo-only/tests/test_check_one_repo_only.py` is a pytest suite over the skip, the download with its retries,
the arguments passed on, `main()`'s exit codes,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
The rules have their own tests in ai-config (`hooks/test-no-one-repo-push.py`).
CI runs the suite in the `one-repo-only` job in `_selftest-content-checks-2.yml`,
followed by real `uses: ./check-one-repo-only` calls over a committed rule.
