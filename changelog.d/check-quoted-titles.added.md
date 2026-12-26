- **`check-quoted-titles`**
  (`check-quoted-titles.yml`): flags a quoted string that cites a titled div or section by its title, where a crossref such as `@exr-squares` belongs (csci201g#452).
  Titles come from every `.qmd` and `.md` file of the repository.
  A title shorter than `min-words` (5 by default) is not matched.
  With `group-separator`, it also reads question-bank titles of the form "Group: part".
  It compares the tree at HEAD with the merge base, fails by default, and `content-checks` runs it.
