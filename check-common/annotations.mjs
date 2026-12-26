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
 * Return the paths, or end the run when a name holds `::` or `##[`, which
 * GitHub Actions can run as a command when a check prints the name.
 */
export function refuseCommandNames(paths) {
  for (const path of paths) {
    if (/::|##\[/.test(path)) {
      console.error(
        `::error file=${escapeProperty(path)}::Rename this file: its name holds '::' or '##[', ` +
          "which GitHub Actions can run as a command when a check prints the name."
      );
      process.exit(1);
    }
  }
  return paths;
}
