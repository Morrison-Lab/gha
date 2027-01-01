# `wait-pages-build`

`preview-deploy.yml` and `cleanup-pr-previews.yml` run this before they push to `gh-pages`,
because each push cancels the GitHub Pages build that is running.

- **One request reads every run, whatever its status.**
  The first version asked for the `queued` runs, then for the `in_progress` ones.
  A Pages build has a build job and then a deploy job, and around the change from one to the other both lists could come back empty.
  On lds, three waits ended there within 20 minutes, and each push then cancelled a build that had only its deploy left (gha#3413).
- **Several waiting deploys may push together when a build ends.**
  Each push cancels the build of the push before it, about 30 seconds in, and the last build carries them all.
  A queue would avoid those half minutes of lost work and make the last preview wait for every build before it.
- **The publish of the main site does not wait.**
  Neither `quarto-publish.yml` nor altdoc's deploy calls this action.
  Their build carries the previews too, and the main site should not be held up by one.
- **The cleanup waits in a job of its own.**
  A wait in its `cleanup` job would hold the `gh-pages` group, which altdoc's deploy shares, for up to 15 minutes.
  The branch would also be checked out before the wait and out of date after it.
- **A timeout is a notice.**
  A late preview is better than none.

## Tests

`python3 .github/actions/wait-pages-build/tests/test_wait_pages_build.py`
