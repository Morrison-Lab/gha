- A file name can no longer add a workflow command to the log of most checks (gha#2918).
  The checks that use the shared file listing, the Markdown and YAML linters, and several others
  now fail, and ask for a new name, when the name of a file they read holds `::` or `##[`.
