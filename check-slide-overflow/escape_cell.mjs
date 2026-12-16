// Text from a build artifact, made safe for one cell of a Markdown table in a
// PR comment. A fork controls that artifact, so the text must not break the
// table, open a link, image or HTML tag, close a code span, or mention a user.
// Backslashes are escaped first, so a trailing backslash cannot undo the
// escape of the character after it. A zero-width space after each `@` stops
// a mention. Text longer than `max` characters is cut, with an ellipsis.
export function escapeCell(text, max = 120) {
  const cut = text.length > max ? `${text.slice(0, max)}...` : text;
  return cut
    .replace(/\\/g, '\\\\')
    .replace(/[|[\]<>`*_!]/g, (c) => `\\${c}`)
    .replace(/@/g, '@​')
    .replace(/[\r\n]+/g, ' ');
}
