- **`check-synced-files`** (new): fails when a pull request edits or deletes a file that the shared-file sync copied into the repository, and names the source to edit instead (ai-config#6964).
  It compares the file with the sha256 in the sync's manifest, so a sync's own pull request passes.
  The content-checks bundle runs it, so a site that calls the bundle gets it with no change.
