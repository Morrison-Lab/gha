- **`check-citation-placement`**
  ([gha#2346](https://github.com/Morrison-Lab/gha/issues/2346), part 1):
  add a diff-scoped composite action and reusable workflow
  that fails when a pull request writes a citation that splits the phrase a `#def-` div defines,
  such as `A **unit vector** [@key] is a vector ...`,
  where psw puts the citation at the end of the sentence.
  A citation that ends its sentence or clause passes,
  and `<!-- check-citation-placement: allow: <reason> -->` marks a deliberate use.
  Blocks by default; only a finding whose term or citation line a PR adds counts.
