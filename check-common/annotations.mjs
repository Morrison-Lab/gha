// The JavaScript twin of diffscope.escape_property (gha#1931).

/**
 * Escape a value for a property of a workflow command, such as `file=`.
 * GitHub ends a property at a comma and the properties at a colon, so a file
 * name holding either one would break the annotation. `%` goes first, or it
 * would escape the escapes.
 */
export function escapeProperty(value) {
  return String(value)
    .replaceAll("%", "%25")
    .replaceAll("\r", "%0D")
    .replaceAll("\n", "%0A")
    .replaceAll(":", "%3A")
    .replaceAll(",", "%2C");
}
