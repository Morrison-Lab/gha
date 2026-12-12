- **`check-stub-sections`**
  ([#2423](https://github.com/Morrison-Lab/gha/issues/2423)):
  add a composite action and reusable workflow, diff-scoped and blocking,
  that flags a stub section:
  a heading whose short body says only, sentence by sentence,
  that its content moved to or is on another page.
  Old ids reach the new page by redirect, so the fix is to delete the stub.
