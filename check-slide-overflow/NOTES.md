# Notes: `check-slide-overflow`

## Running it locally

You can run the check on a site that is already rendered, such as before you push a change to a notes page (gha#3317).
From the root of a checkout of this repository:

```bash
PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm ci --prefix check-slide-overflow --no-audit --no-fund
CSO_CHROMIUM=/opt/pw-browsers/chromium \
  node check-slide-overflow/check_slide_overflow.mjs --site-dir <path to _site> --baseline-dir "" --fail false
```

- `CSO_CHROMIUM` names a Chromium that is already installed, so Playwright downloads none.
  The path in the example is the one in a Claude Code cloud session.
- An empty `--baseline-dir` reports every slide that runs past its frame.
  To see only the slides that a change makes worse, give it a render of the site from before the change.
- `--fail true` makes the script exit 1 when it finds a slide.
- Copying only this directory to another place breaks the script, because it imports helpers from `../check-common/`.
- A cloud session can refuse `cdn.jsdelivr.net`, from which a deck loads MathJax.
  A deck with math is then not measured, and the script reports it as a warning.
  The script exits 2 when it measured no deck at all, even with `--fail false`.
- Do not run it on Ezra's computer or on a self-hosted runner, because it starts headless Chromium.
  The action skips itself on a self-hosted runner for the same reason (gha#2108).

Git ignores the `node_modules` directory that the first command makes.
