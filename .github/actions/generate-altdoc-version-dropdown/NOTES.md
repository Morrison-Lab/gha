# Notes: `.github/actions/generate-altdoc-version-dropdown`

## Design

- `.github/actions/generate-altdoc-version-dropdown/` and
  `.github/actions/generate-altdoc-landing-page/` - Python composites wrapping
  the scripts `altdoc-multiversion-docs.yml` needs (rewrite the navbar
  "Versions" dropdown; generate the root redirect landing page, and -- when
  the `legacy-paths` input is set -- a root `404.html` redirecting retired
  version directories to their replacements, gha#301). Ported from
  `d-morrison/rpt`'s bespoke `.github/scripts/` copies, generalized to derive
  the docs base URL and default branch from the caller's own context instead
  of a hard-coded repo (see `UCD-SERG/serocalculator#504`). Both invoke
  `.github/actions/resolve-altdoc-base-url/resolve_base_url.py` directly via a
  `github.action_path`-relative path (the `build-reviewer-args` idiom
  described in `../build-reviewer-args/NOTES.md`) rather than nesting a `uses: ./...` step -- a relative
  local path inside a composite action resolves against the top-level
  workflow's own checkout, not the repo the enclosing composite was fetched
  from, so a nested `uses:` step would fail to find `action.yml` for any real
  consumer (gha#284 review). Sharing the script this way still gives both
  composites one source of truth for the base-URL derivation instead of each
  carrying its own copy. Within `generate-altdoc-landing-page`, its two
  generator scripts (the landing page and the gha#301 legacy-path `404.html`)
  share `_site_output.py` for the `OUTPUT_DIR`/`DOCS_BASE_URL` plumbing they
  both need -- including the `site-root` default, which has to agree with
  `action.yml`'s own `output-dir` default and is asserted to by a test rather
  than left to a comment (gha#303 review). `generate-altdoc-version-dropdown`
  likewise splits its version-labeling and navbar-rewriting helpers into
  `navbar_version.py` (gha#307): those are pure functions, so they get unit
  tests, while importing the script itself would run its whole top-level flow
  (git lookups, a required `DOCS_BASE_URL`). That module also owns the two
  label suffixes (`" (stable)"`, `" (dev)"`), so the menu's own label is
  built in the same shape as the entries it sits above rather than drifting
  into a second format. The *version* in that label can still differ from
  the `(dev)` entry's, and deliberately does on a PR preview: the label
  comes from the rendered checkout's own `DESCRIPTION` (`local_version`),
  while the `/dev/` entry always names the default branch's version
  (`dev_version`, read from `origin/<default-branch>`). A PR that bumps
  `DESCRIPTION` therefore shows its own version in the navbar while the
  menu still points `/dev/` at what is actually deployed there -- both
  correct, since the reader is looking at the PR's build, not `/dev/`.

## Tests

The `altdoc-docs` job in `_selftest.yml` exercises
`generate-altdoc-version-dropdown`, `generate-altdoc-landing-page`, and
`resolve-altdoc-base-url` (see its own notes) directly against a throwaway
fixture: a separate git-init'd
package directory (not this checkout) with two release tags, asserting the
composite picks the correct latest/previous tags and dev version and rewrites
the navbar "Versions" block and root-redirect HTML correctly.

It calls `generate-altdoc-version-dropdown` four times, over three fixtures.
Twice over the one above: first with no `current-version`, covering the
inference path and the dev-build labeling, then with
`current-version: v0.1.0`, covering an explicit release build. That second
call also proves two things only a re-run can: that the generated-by marker
keeps the block findable after the first run replaced its
`- text: Versions` anchor, and that the navbar badge is replaced rather than
stacked.

The third call uses a **clone** of that fixture, whose own `DESCRIPTION`
is bumped to `0.2.0.9000` while `origin/main` still holds `0.1.0.9000`. That
is the only way to pin the PR-preview divergence described in the Design
section above -- the menu's label and badge naming the branch's version while
the `/dev/` entry names the default branch's. A unit test cannot reach it:
`resolve_current_version()` takes one version, and the split between
`local_version` and `dev_version` lives in `generate_version_dropdown.py`
itself (gha#308 review). `navbar_version.py`'s own pytest suite
(`generate-altdoc-version-dropdown/tests/test_navbar_version.py`) covers the
label resolution and YAML rewriting offline; the job runs it alongside
`generate-altdoc-landing-page`'s.

A fourth call, over a fresh clone of the same fixture, pins the
`release-tags` input (gha#287): passed `v9.9.9` (a tag the fixture repo was
never actually tagged with, alongside its real `v0.1.0`), the composite must
use that list as-is rather than falling back to its own `gh api`/`git tag`
discovery, so `latest-tag` comes back `v9.9.9`.
This is what proves the `release-tags` passthrough is load-bearing rather
than a no-op default: every other call in this job leaves `release-tags`
empty and no `github-token`, so it exercises the composite's own `git tag`
fallback instead -- a different mechanism from `altdoc-multiversion-docs.yml`'s
"Determine latest stable release tag" step, which only ever calls `gh api`
with no `git tag` fallback of its own.
On the production path (the real workflow calling the real composite) only
the workflow step's `gh api` call ever runs; the composite's own discovery,
in either form, never fires there once `release-tags` is set.

The same job also covers the `legacy-paths` 404 redirect at three levels:
`generate-altdoc-landing-page/tests/test_legacy_redirects.py` (pytest, the
`old=new` parsing and its fail-fast validation), a real `uses:` call to the
composite with `legacy-paths` set, and
`generate-altdoc-landing-page/tests/run-redirect-js-tests.mjs`, which
*executes* the generated page's redirect script under node with a stubbed
`window` against a table of request paths. That last one exists because the
Python tests can only assert the mapping reaches the page as text -- whether
a given request then lands in the right place is a separate question, and
getting it wrong is silent (a bad redirect still renders a plausible
not-found page). Its table includes the paths that must *not* redirect: a
genuinely missing page under `/dev/` would otherwise bounce forever.

It does not
exercise the full `altdoc-multiversion-docs.yml` reusable workflow end-to-end
(the render + multi-target `gh-pages` deploy is a real write side effect
selftest can't run); that layer is validated by real consumer usage once
merged and released, the same precedent `dependabot-review`'s
reusable-workflow layer follows.
