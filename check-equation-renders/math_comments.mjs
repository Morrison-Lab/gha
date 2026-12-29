// check-one-function-per-file: allow-multiple
// Find a `%` comment that changes what its formula shows (gha#3170).
//
// TeX drops a comment wherever it stands. MathJax does not when the comment
// stands between two arguments of a macro: it takes the `%` as the next
// argument and typesets the rest of the comment. No error node marks that, so
// each engine typesets such a formula twice, with its comments and without
// them (`versions`), and compares the two results (`differ`).

// The `%` of `\%` is a percent sign; the one of `\\%` starts a comment after a
// line break.
const COMMENT = /(?<!\\)((?:\\\\)*)%[^\n]*/g;

export function stripComments(tex) {
  return tex.replace(COMMENT, '$1');
}

// The formula with and without its comments, or null when it has none.
// Neither keeps its label, since MathJax refuses a label that it has seen and
// the page has typeset this formula once already.
export function versions(tex) {
  const source = tex.replace(/\\label\s*\{[^}]*\}/g, '');
  const bare = stripComments(source);
  return bare === source ? null : [source, bare];
}

// Whether the MathML of the two versions shows different formulas.
export function differ(shown, wanted) {
  // Both engines already report a formula with an error, and its MathML holds
  // the TeX source, comments included.
  if (`${shown}${wanted}`.includes('data-mjx-error')) return false;
  // MathJax 4 copies the TeX source into `data-latex` and `data-semantic-*`
  // attributes, which show nothing on the page.
  const visible = (mathML) => mathML.replace(/ data-(?:latex|semantic)[\w-]*="[^"]*"/g, '');
  return visible(shown) !== visible(wanted);
}

export function commentMessage(tex) {
  const comment = [...tex.matchAll(COMMENT)].map((match) => match[0]).join(' ').trim();
  return 'a % comment shows in the formula or changes it; put it after the last argument of the macro, '
    + `and write a percent sign as \\%: ${comment.slice(0, 120)}`;
}
