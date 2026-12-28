# `push-pr-preview`

Deploys or removes one pull request's preview on the preview branch.
`altdoc-multiversion-docs.yml` calls it,
and `preview-deploy.yml` holds the same script inline until it can call this action (gha#2228).

- **It is a sparse partial clone, not pr-preview-action's checkout.**
  The action's deploy checks out every file on the branch,
  which took about 9 minutes on lds (gha#2226).
  Keep `rossjrw/pr-preview-action` with `action: none` for the preview URL and version it prints.
- **The step limit belongs to the caller.**
  Put `timeout-minutes: 10` on the step that uses this action,
  as `preview-deploy.yml` does, so a hang fails with a readable log.
- **A caller serializes pushes only through retries.**
  A rejected push fetches again and redoes the copy, up to 5 times.
- **The artifact is untrusted.**
  The script drops `.git`, `.github`, and `.gitignore` from the copy,
  and ignores workflow commands in git's output (gha#2945, gha#2948).

## Tests

`python3 .github/workflows/scripts/tests/run-preview-deploy-push-tests.py` runs the script against a local bare repository,
and runs `preview-deploy.yml`'s inline copy the same way until that copy is replaced.
