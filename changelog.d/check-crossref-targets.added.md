- **`check-crossref-targets`**
  (`check-crossref-targets.yml`): flags a crossref, such as `@exr-squares`, whose id nothing defines, so Quarto would print `?@exr-squares` (csci201g#452).
  In `document` scope the id must be in the same document or a file it includes.
  In `site` scope, the default, it must be in some `.qmd` or `.md` file of the repository.
  It compares the tree at HEAD with the merge base, warns by default, and `content-checks` runs it.
