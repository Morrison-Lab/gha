- `check-caller-permissions` downloads gha once per pinned ref,
  as one archive, instead of one file per called workflow.
  A repository with many callers no longer fails its check
  when GitHub refuses some of a burst of downloads (gha#2935).
