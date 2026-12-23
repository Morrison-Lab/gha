- A preview or publish with a restored freeze runs a page again
  when a `.qmd`, `.md`, or `.ipynb` file that the page embeds or reads in code changed,
  or a file read by a script that the page names or a Python module that it imports (gha#2629).
  Before, the page kept its old content.
  An incremental preview renders such a page too.
