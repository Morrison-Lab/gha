- **`check-heading-titles`**: fails a remark title that joins two topics with ", and" and no earlier comma, such as "Notation, and the inclusive 'or'", since such a remark makes two points that belong in two divs (#3012, Morrison-Lab/psw#1052).
  The rule judges remarks only, and `<!-- check-and-in-titles: allow: <reason> -->` passes a remark whose two halves are one point.
