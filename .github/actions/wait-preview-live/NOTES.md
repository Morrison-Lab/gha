# `wait-preview-live`

`preview-deploy.yml` runs this action after it pushes a preview to `gh-pages`, and posts the preview-link comment when it ends (gha#3415).

- **It reads the served file, not the Pages API.**
  Before the push, the job writes `preview-stamp.txt` into the preview.
  The file holds the run's id and attempt number.
  Once the preview's URL serves that text, a Pages build that includes the push is live.
  The Pages API would need `pages: read`, and a reusable workflow can only use the permissions its callers grant, so every caller would have to change.
- **It holds the deploy job's runner.**
  The wait lasts about 2 to 3 minutes on lds, and at most `live-wait-minutes`.
  The other way is a small caller workflow that edits the comment when `pages-build-deployment` completes.
  It holds no runner, but every caller needs a new stub.
- **A redirect ends the wait at once.**
  A private Pages site sends a reader to sign in, and this job cannot sign in.
  On 2027-01-01 a private lab site answered an unauthenticated read with HTTP 302 to `github.com/pages/auth`, at its root and at a preview's stamp path alike.
- **A timeout is a log line, not a notice.**
  The annotation gate would fail every caller's commit on a notice it does not allow (gha#2232).
  The comment is posted either way and says whether the page was live.

## Tests

`python3 .github/actions/wait-preview-live/tests/test_wait_preview_live.py`
