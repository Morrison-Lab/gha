#!/usr/bin/env bash
# Put a `sudo` shim first on PATH so `sudo -E` keeps the environment under
# sudo-rs (gha#2357).
#
# Ubuntu 26.04 runners ship sudo-rs, which ignores `-E` ("preserving the entire
# environment is not supported") and resets the environment.
# r-lib/actions' "Install pak" step runs
#   sudo -E --preserve-env=PATH env R -q -e 'dir.create(Sys.getenv("R_LIB_FOR_PAK"))'
# so under sudo-rs `R_LIB_FOR_PAK` is empty and R stops with
# "zero-length 'path' argument".
#
# The shim leaves every other call alone.
# For a call whose options are only `-E` and `--preserve-env[=...]`, it drops them
# and re-passes the caller's environment as `env NAME=VALUE` arguments,
# which works the same under sudo and sudo-rs.
# Any call with another option (such as `-u user`) goes to the real sudo unchanged,
# so it still loses its environment under sudo-rs.
# Option parsing stops at the first word that is not an option,
# so a `-E` that belongs to the command (`sudo -E grep -E foo f`) is kept.
#
# Running the script twice in one job is safe:
# the real sudo is looked up on PATH without the shim directory.
#
# Usage: install-sudo-env-shim.sh   (appends the shim directory to GITHUB_PATH)
# Test hook: SUDO_SHIM_DIR overrides the shim directory.

set -euo pipefail

shim_dir="${SUDO_SHIM_DIR:-${RUNNER_TEMP:-${TMPDIR:-/tmp}}/sudo-env-shim}"

# Drop the shim directory from PATH, so a second run finds the real sudo.
clean_path=$(printf '%s' "$PATH" | tr ':' '\n' | grep -vxF "$shim_dir" | paste -sd: -)
real_sudo=$(PATH="$clean_path" command -v sudo || true)
if [ -z "$real_sudo" ]; then
  echo "No sudo on this runner; no shim needed."
  exit 0
fi

if ! "$real_sudo" --version 2>&1 | grep -qi 'sudo-rs'; then
  echo "sudo is not sudo-rs; no shim needed."
  exit 0
fi

mkdir -p "$shim_dir"

# The shim body is quoted, so nothing in it expands while it is written.
# REAL_SUDO is the only value substituted, by sed, after the write.
cat > "$shim_dir/sudo" <<'SHIM'
#!/usr/bin/env bash
set -euo pipefail
real_sudo="REAL_SUDO"
keep_env=false
other_option=false
while [ "$#" -gt 0 ]; do
  case "$1" in
    -E | --preserve-env) keep_env=true; shift ;;
    --preserve-env=*) shift ;;
    -*) other_option=true; break ;;
    *) break ;;
  esac
done
if [ "$keep_env" != true ] || [ "$other_option" = true ] || [ "$#" -eq 0 ]; then
  exec "$real_sudo" "${ORIGINAL_ARGS[@]}"
fi
vars=()
while LC_ALL=C IFS= read -r -d '' kv; do
  case "$kv" in
    _=* | SUDO_*=*) ;;
    *) vars+=("$kv") ;;
  esac
done < <(env -0)
exec "$real_sudo" /usr/bin/env "${vars[@]}" "$@"
SHIM

# The fallback needs the untouched arguments, saved before the parse loop.
sed -i 's#^keep_env=false$#ORIGINAL_ARGS=("$@")\nkeep_env=false#' "$shim_dir/sudo"
sed -i "s#REAL_SUDO#${real_sudo}#" "$shim_dir/sudo"
chmod +x "$shim_dir/sudo"

if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$shim_dir" >> "$GITHUB_PATH"
fi
echo "Installed sudo shim at $shim_dir/sudo (real sudo: $real_sudo)."
