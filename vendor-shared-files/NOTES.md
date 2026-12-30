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
- **An extension row copies a whole folder, and only over a copy the site already has.**
  A list of an extension's files would miss each file added upstream,
  and an install in every site would add filters nobody asked for.
  `quarto update` was the alternative, but someone has to run it in each site,
  and it needs a tag or a branch name that a copy does not record.
- **Every bundle brings in the extension rows**,
  so an extension added to `quarto-extensions.csv` needs no edit in the sites that already name a bundle.
- **`site-includes.csv` does the same for a single file that only some sites use.**
  A row in `notes-site.csv` would add the file to a site whose pages never load it.
  Here a site without a copy is left alone, and a site with one is kept current.
- **A copy with no `_extension.yml` gets only the files it has.**
  lads and mds took single filters from qwx, and list them by path.
- **Only an extension whose copies hold no local change worth keeping has a row.**
  On 2026-12-28 every copy matched some commit of its repository, except in `equation-anchors`:
  six copies differed in the metadata file alone, and the dds copy was an older form of the current code.
  Copies of `div-anchors`, `slidebreak`, and `revealjs-html-links` differ too, and have no row:

  - Most sites run a `div-anchors` older than its repository, and the current one looks different,
    so qwt tries it first.
  - `slidebreak` does the same thing on slides in every copy, so an update would change nothing a reader sees.
  - lds and dds rewrote `revealjs-html-links`, and their version has to go upstream first.
- **gha merges the sites' sync pull requests itself**, once their checks and review pass
  ([`merge-sync-prs.yml`](../.github/workflows/merge-sync-prs.yml)).
  The job runs when gha's selftest finishes on `main`, and on a schedule that GitHub often starts hours late.
  A workflow in each site would have needed one more pull request per site,
  and GitHub's own auto-merge waits only for required checks, which several sites do not have.
  The job knows the sync's commits by their author and message, which git does not prove.
  Someone who can push to a site could forge both, but could also change the site directly.
  A site's checks do not run `dependency-graph.js`,
  so gha's own selftest draws every site's published graph in a browser before a change to that script can reach the sites.
- **The same job lists a sync pull request that is still held a day after it opened** in one gha issue
  ([gha#3207](https://github.com/Morrison-Lab/gha/issues/3207)),
  unless it has the `hold-sync` label.
  Without the issue, a held one shows only in the summary of a green run.
  A red run would tell people too, but it would turn `main` red.
- **The same job starts the sync in each site with an old copy**
  ([gha#3234](https://github.com/Morrison-Lab/gha/issues/3234)),
  so a change does not wait for the site's Monday run.
  `start_stale_syncs.py` works out a site's files with this folder's own `plan_files` and `with_folders`,
  so the two cannot disagree about what a site holds.
  It compares the hashes git keeps of the files, not the commits in the manifest:
  a manifest does not list a file that was added to a bundle or an extension after the site's last sync.
  A workflow in each source repository would have started the syncs sooner,
  but each one would have needed a token that reaches every site.
- **A site's sync starts at most once in 24 hours this way**,
  because each new sync pull request costs the site a build and a review.
  A site whose sync workflow someone turned off is skipped, and only the job's summary says so,
  because turning it off is a choice.
