# Notes: `condor-batch`

## Design

- `condor-batch/` holds `condor-batch.sh`, which `.github/actions/condor-batch` runs to send a job's steps to the WWU CS clusters as one HTCondor job,
  and `image/`, the Apptainer recipes those jobs run in.
  A repository that needs its own render image uses `image/repo-ci.def` through `image/build-repo-ci.sh <repo>`,
  and declares what differs in its own `.github/ci-image/` (`apt-packages.txt`, `tlmgr-packages.txt`, and the required `test.sh`),
  rather than gaining a recipe here (gha#2064).
  `.github/actions/student-copy-render` runs a grading repository's student-copy check as one such job, with its lines from `student-copy-render/`.
  The job first installs any `renv.lock` package the image lacks into its own user library (gha#3087),
  so a new package needs no image rebuild before its pull request can pass.
  Rebuild the image when convenient, to save that install on every run.
  With `student-qmd-sources`, the same job writes, checks, and renders the student `.qmd` files (gha#2254),
  so a runner that only submits jobs needs no Quarto.
  The job receives nothing but the checkout,
  so the action first copies the `student-qmd` and `check-common` scripts into `.gha-student-qmd/` there.
  A new directory that those scripts import from has to join that copy.
- `exclude-nodes` keeps a job off nodes that start jobs and then hang (gha#2312).
  A node like that has free slots, so it draws jobs, and each one waits there until `wait-minutes`, or until the caller's job timeout when that input is empty.
  A short name such as `c-0-0` is refused, because HTCondor would match it to no node and exclude nothing without a message.
  A partial name such as `c-0-0.cluster` is accepted but excludes nothing, and so is an IP address.
  Copy the name from the cluster's own output (`condor_status -af Machine`).
  The names become a `requirements` line in the submit file.
  HTCondor [joins its default clauses to that line](https://htcondor.readthedocs.io/en/v8_8/man-pages/condor_submit.html) with "and",
  so the job still gets a machine with enough disk and memory.
  The reusable workflows read the names from the variable `CI_CLUSTER_EXCLUDE_NODES`.
- Each job prints one line with the machine it runs on, the machine's processor, and its load when the job started (gha#3263).
  Compare those lines before changing the order in which the heads are tried, or before adding a machine to `exclude-nodes`.
  The name comes from the file `$_CONDOR_MACHINE_AD`, which HTCondor writes for each job, so it is the name that `exclude-nodes` takes.
  Without that file, the line gives the output of `hostname`, which can be a short name.
- `github-token` gives the steps a GitHub token as `GITHUB_PAT` (gha#2306).
  Every cluster node reaches GitHub from one public address,
  so without a token all the lab's jobs share GitHub's limit of 60 anonymous requests an hour,
  and `remotes::install_deps()` fails for a package that names GitHub packages under `Remotes:`.
  The token goes to the head on ssh's stdin, never on a command line,
  and the head writes it to an owner-only file, just before it submits the job, for HTCondor to transfer.
  The job deletes its copy before the first step,
  and HTCondor deletes the job's scratch directory when the job ends.
  The head deletes its copy when the job ends, when it cannot be submitted, or when the run is cancelled.
  Two failures can leave the copy there until a later job's sweep:
  a head that stops answering,
  and, for a caller that sets no `output`, a disk that fills up while the run reconnects.
  A `github.token` expires when the workflow job ends, and a personal access token does not,
  so do not pass a personal one.
  A step can still read the token from its environment, so pass only a token that can read and not write.
  `r-cmd-check.yml`, `test-coverage.yml`, `pkgdown`, `preview`, and `quarto-publish` pass `github.token`,
  since the reusable workflows' cluster jobs hold only `contents: read`.
  A job that calls one of those composite actions directly must hold only `contents: read` too.
  `student-copy-render` passes none, because no reusable workflow here fixes its job's permissions.
  `github.token` reads its own repository and public ones,
  so a private GitHub package in another repository still cannot be installed.
