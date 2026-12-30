# Notes: `.github/actions/choose-push-token`

## Design

- `sync-shared-fragments.yml` and `sync-upstream.yml` call it before the checkout.
  It wraps `scripts/choose-push-token.sh`.
- GitHub answers 403 both to a token without access and to one over its request limit.
  Only the message in the answer tells them apart, so the script reads and prints it.
- A token over its limit fails the step instead of falling back (gha#3272).
  The built-in token would push a pull request whose checks wait until a person approves them.
  For a site that runs `sync-site-scaffolding.yml`, `start_stale_syncs.py` starts the sync again a day later if a copy is still old.
- The step does not wait for the limit to reset.
  That can take an hour, and the sync jobs stop after 45 minutes.
- The HTTP status decides, not `curl`'s exit code.
  On the `ubuntu-26.04` runner, `curl` exited 0 on a 429 that asked for a wait longer than `--retry-max-time`,
  and the first version of the script took that as a working token.
  The `curl` 8.5.0 of a local machine exits nonzero there, so only the selftest showed it.

## Tests

`python3 -m pytest .github/workflows/scripts/tests/test_choose_push_token.py` runs the script against a local server.
The `sync-shared-fragments-vendor` job in `_selftest.yml` runs it,
then runs the action once with a token that works and once with none.
