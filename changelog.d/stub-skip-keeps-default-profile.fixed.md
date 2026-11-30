- `quarto-publish` and `preview` now keep the project's active profiles in the
  stub-skip render (gha#2234).
  An explicit `--profile gha-skip-stubs` replaced `profile: default:`,
  so a project whose render list lives in its default profile (mds) rendered
  no page in docx and revealjs, and exited 0.
  `redirect-stubs.py --active` prints the profiles the render uses.
