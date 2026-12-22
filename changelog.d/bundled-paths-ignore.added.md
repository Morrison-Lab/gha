- `paths-ignore` input for six checks that lacked it, so the shared
  `defaults: paths-ignore` of `content-checks` now reaches them:
  `check-bare-yes-no`, `check-base-r-tabs`, `check-code-fold`,
  `check-code-messages`, `check-def-title-synonyms`, and
  `check-def-wiktionary` (gha#2493, gha#2502).
