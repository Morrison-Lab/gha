- A file name can no longer add a workflow command to the log of most checks (gha#2918).
  The linters for Markdown, Quarto, and YAML, the checks that use the shared file listing, and several others
  now fail, and ask for a new name, when the name of a file they read holds `::` or `##[`.
