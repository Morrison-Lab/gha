// check-one-function-per-file: allow-multiple
// The JavaScript twins of diffscope's escape_property (gha#1931) and
// refuse_command_names (gha#2918).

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

/**
 * Return the paths, or end the run when a name holds a workflow command:
 * `##[`, or a line break and then `::`, which GitHub could run from the log.
 */
export function refuseCommandNames(paths) {
  for (const path of paths) {
    if (/[\r\n].*::|##\[/s.test(path)) {
      console.error(
        `::error file=${escapeProperty(path)}::Rename this file: its name holds '##[', ` +
          "or a line break and then '::', which GitHub Actions could run as a command."
      );
      process.exit(1);
    }
  }
  return paths;
}
