- `check-result-titles` no longer flags titles that are already sentences
  because its verb list lacked their verb,
  such as "A linear map sends zero to zero",
  "Holm's procedure controls the family-wise error rate",
  and "Deviations from the sample mean sum to zero" ([gha#2169](https://github.com/Morrison-Lab/gha/issues/2169)).
  A word that is often a noun, such as `controls`, `estimates`, or `sums`,
  counts only when a word that opens an object follows it,
  so "Level sets of a linear function" is still flagged.
