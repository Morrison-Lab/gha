# shellcheck shell=bash
# check-one-function-per-file: allow-multiple
# The bash twins of diffscope's escape_property (gha#1931) and
# refuse_command_names (gha#2918), and a wrapper for an outside tool (gha#2930),
# to `source` from a check's script.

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

# Run a tool whose output can hold a file name or a line of a file, and keep
# GitHub Actions from running a command in it (gha#2930). GitHub ignores every
# command until it reads the token, so the tool must not know the token.
# The tool's errors go to standard output too, since GitHub reads the two
# streams separately and could read an error after the last line.
# A tool sees a local variable that shares its name with an exported one,
# so these two have names that no caller uses.
without_commands() {
  local gha_stop_token gha_tool_status=0
  gha_stop_token=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  echo "::stop-commands::${gha_stop_token:?no random token}"
  "$@" 2>&1 || gha_tool_status=$?
  printf '\n::%s::\n' "$gha_stop_token"
  return "$gha_tool_status"
}
