- **`check-deleted-files`** (new): fails when a pull request deletes a file that `globs` names as kept, such as a question-bank fragment, and the ledger (`DELETED.md` by default) has no row giving the reason (csci201g#452).
  It is opt-in: with no `globs`, it examines nothing.
