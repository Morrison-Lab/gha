# shellcheck shell=bash
# check-one-function-per-file: allow-multiple
# The bash twins of diffscope's escape_property (gha#1931) and
# refuse_command_names (gha#2918), to `source` from a check's script.

# A comma ends a workflow command's property and a colon ends the properties,
# so a file name holding either is escaped. `%` goes first.
escape_property() {
  local property=${1//'%'/%25}
  property=${property//$'\r'/%0D}
  property=${property//$'\n'/%0A}
  property=${property//:/%3A}
  printf '%s' "${property//,/%2C}"
}

# End the run when a name holds `::` or `##[`, which GitHub Actions can run as
# a command when a check prints the name.
refuse_command_name() {
  if [[ "$1" == *::* || "$1" == *'##['* ]]; then
    echo "::error file=$(escape_property "$1")::Rename this file: its name holds '::' or '##[', which GitHub Actions can run as a command when a check prints the name."
    exit 1
  fi
}
