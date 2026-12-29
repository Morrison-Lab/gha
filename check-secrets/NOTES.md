# Notes: `check-secrets`

## Design

  `check-secrets/` (shell) is the deliberate counter-example to that pattern:
  it is the one check that scans **history** rather than a diff,
  because a secret committed and later removed stays fetchable through the
  API,
  so diff-scoping would miss the case the capability exists for.
  It refuses a shallow clone rather than reporting a partial scan clean,
  and it wraps the MIT gitleaks CLI rather than
  `gitleaks/gitleaks-action`,
  which is proprietary and needs a paid licence for organization accounts.

## Tests

`check-secrets/tests/test-build-config.sh` is a shell suite over
`build-gitleaks-config.sh`, the script that turns the `paths-ignore`,
`allowlist-file`, and `config` inputs into the gitleaks TOML the scan runs
under.
That generator is the piece worth testing because its failure mode is
one-directional: a bug there widens an allowlist and quietly suppresses real
findings, so the check goes green rather than breaking.
Run it with `bash check-secrets/tests/test-build-config.sh`; CI runs it as the
`secrets-tests` job in `_selftest.yml`, alongside a `secrets` job that
exercises the real composite against the full history of this repo's source branches -- the same
"local composite, not yet the `@v2`-pinned reusable-workflow chain" precedent
`phi` and `new-line-breaks` use.

Two of its cases are the ones to keep if the suite is ever trimmed.
A pattern carrying `'''` is refused rather than written, since a TOML literal
string has no escapes and one would truncate the array, changing which
findings are suppressed; that case was confirmed to fail when the guard is
stubbed out.
And a named-but-missing `config`/`allowlist-file` is an error rather than a
silent fall back to the default ruleset -- a typo'd path must not read as "no
allowlist".

`check-secrets/tests/test-generated-config.sh` runs the real gitleaks under
the generated config, as a step of the `secrets` job, since the text of the TOML
does not show what gitleaks makes of it: an allowlist's `paths` and `regexes`
are alternatives unless the table sets `condition = "AND"` (gha#2116).

The `secrets` job scans every branch except `gh-pages`,
and `secrets-full-scan.yml` scans all of them once a week (gha#3159).
`check-secrets/tests/test-skip-pages-branch.sh` runs the real gitleaks with the job's own `log-opts` value,
on a clone whose branches each hold a credential,
and checks that only the one on `gh-pages` goes unreported.
Both of its failures would be silent in the job itself:
`--exclude` after `--all` skips nothing,
and a pattern such as `*gh-pages` also skips a source branch.

`check-secrets/tests/test-scan-secrets.sh` covers the other half, and exists
because the `secrets` job structurally cannot.
That job runs against this repo's own history, which is clean by design and by
measurement, so it always takes the zero-findings early return -- meaning the
`fail`-keyed branches, the annotation loop, the step summary, and the exit code
never execute in CI.
Round 1 of gha#385's review found a fail-open `fail` bug in exactly that region
while both selftest jobs stayed green, which is the same shape as the
lesson in [the `check-new-line-breaks` notes](../check-new-line-breaks/NOTES.md): a step that cannot fail
proves nothing about the code past the point it returns.

The fix is a **stub `gitleaks`** on `GITLEAKS_BIN_DIR` that writes a canned
report and exits 0, so the real branching runs offline with no download and no
network.
Reintroducing either of the two bugs those tests were written for -- the
fail-open comparison, or truncating the fingerprint to a 12-character SHA --
turns two assertions red each; both were confirmed by mutation rather than
assumed.

**Its fixtures carry no credential-shaped strings, deliberately.** The
`secrets` job scans this repo's own history, so a realistic dummy token in a
committed fixture would trip it forever after -- the committed-fixture trap
the Tests section of `CLAUDE.md` describes, in the one form no runtime generation can
undo, since the commit that added it stays in history.
The canned report the stub writes carries only `RuleID`, `File`, `StartLine`,
`Commit`, and `Fingerprint`, never `Match` or `Secret`, for the same reason.
