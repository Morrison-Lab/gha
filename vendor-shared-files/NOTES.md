# vendor-shared-files

- **A bundle is a list kept here, not in each site.**
  Each site used to list its shared files in its own workflow,
  so a new shared file needed a pull request in every site,
  and a renamed one stopped that site's sync until someone edited the list (gha#3009).
- **A bundle cannot write under `.github/workflows/`.**
  A file there would change what a site's automation may do.
  `dest-files` has no such limit, because the site writes it itself.
- **One source repository keeps the manifest's older form**, with `source_repo` and `source_ref` at the top.
  Every existing caller has one, and a new form would open a pull request in each site that changes nothing but the manifest.
  With several repositories, each file's record names its own.
- **Only `source-repo` can be read at a ref other than `main`.**
  A bundle's files come from the repositories' published state, and no caller has needed another.
- **A missing file is found in the repository's file tree.**
  The commits API cannot tell: a deleted file's last commit is its deletion.
- **The run fails after the pull request opens, not before**,
  so one stale line does not hold back the rest and someone still sees it on a scheduled run.
