- `check-heading-siblings` now also flags a sidebar section or navbar menu in a Quarto config file (`_quarto*.yml`) that holds one entry,
  when a pull request adds, changes, or deletes a line of it (`sidebar`, default on; `sidebar-globs`).
  A module with a single page is linked directly in the sidebar, not as a subpage (Ezra, 2026-12-10).
