- `check-heading-titles` flags a `]` outside braces in the title of a theorem-type div,
  as in `The uniform distribution on $[0, 1]$` or a link to an anchor on the page,
  because LaTeX ends the title there and the PDF build fails (gha#1997).
