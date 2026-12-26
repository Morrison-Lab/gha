- A file name can no longer add a workflow command to a check's log (gha#2918).
  The Markdown and YAML linters, the junk-file check, and the checks that use the shared file listing
  now fail, and ask for a new name, when a name holds `##[`, or a line break and then `::`.
