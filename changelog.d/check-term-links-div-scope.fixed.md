- `check-term-links` reads a div as one scope:
  a heading, a nested div, or a tabset inside it no longer makes the next use of a linked term
  a first use again, and each tab continues the div around it.
  "Estimated" after a linked "estimate" is no first use when both name one definition,
  and "product" and "equals" by themselves are no longer terms
  ([#2238](https://github.com/Morrison-Lab/gha/issues/2238)).
