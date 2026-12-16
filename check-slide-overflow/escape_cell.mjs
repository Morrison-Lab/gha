// Text made safe for one cell of a Markdown table: backslashes are escaped
// first, so a title ending in a backslash cannot turn the escaped pipe after
// it back into a column separator.
export function escapeCell(text) {
  return text.replace(/\\/g, '\\\\').replace(/\|/g, '\\|');
}
