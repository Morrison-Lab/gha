# Notes: `.github/actions/pack-review-payload`

## Design

- `.github/actions/pack-review-payload/` -- writes the files
  `claude-code-review.yml`'s posting job needs (`payload.json` plus optional
  `review.txt` / `denied_tools.txt`) and uploads them as a workflow artifact
  (gha#580).
  The model job (`claude-review`) holds `contents: read` and cannot post;
  `post-review` downloads this artifact and holds
  `pull-requests: write` / `issues: write`.
  Located via `github.action_path` because callers checkout their own repo.
  `_selftest.yml` exercises it via a local `./` ref (`upload: false`);
  the reusable workflow's `@v2` call is the usual bootstrap gap until the
  tag slides.
