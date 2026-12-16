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
# For a call that passes `-E` on a host whose sudo is sudo-rs, it drops `-E`
# and `--preserve-env`, and re-passes the caller's environment as `env NAME=VALUE`
# arguments, which works the same under sudo and sudo-rs.
#
# Usage: install-sudo-env-shim.sh   (appends the shim directory to GITHUB_PATH)

set -euo pipefail

real_sudo=$(command -v sudo || true)
if [ -z "$real_sudo" ]; then
  echo "No sudo on this runner; no shim needed."
  exit 0
fi

if ! "$real_sudo" --version 2>&1 | grep -qi 'sudo-rs'; then
  echo "sudo is not sudo-rs; no shim needed."
  exit 0
fi

shim_dir="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/sudo-env-shim"
mkdir -p "$shim_dir"

# The shim body is quoted, so nothing in it expands while it is written.
# REAL_SUDO is the only value substituted, by sed, after the write.
cat > "$shim_dir/sudo" <<'SHIM'
#!/usr/bin/env bash
set -euo pipefail
real_sudo="REAL_SUDO"
keep_env=false
args=()
for arg in "$@"; do
  case "$arg" in
    -E | --preserve-env) keep_env=true ;;
    --preserve-env=*) ;;
    *) args+=("$arg") ;;
  esac
done
if [ "$keep_env" != true ] || [[ "${args[0]:-}" == -* ]]; then
  exec "$real_sudo" "$@"
fi
vars=()
while IFS= read -r -d '' kv; do
  case "$kv" in
    _=* | SUDO_*=*) ;;
    *) vars+=("$kv") ;;
  esac
done < <(env -0)
exec "$real_sudo" /usr/bin/env "${vars[@]}" "${args[@]}"
SHIM

sed -i "s#REAL_SUDO#${real_sudo}#" "$shim_dir/sudo"
chmod +x "$shim_dir/sudo"

if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$shim_dir" >> "$GITHUB_PATH"
fi
echo "Installed sudo shim at $shim_dir/sudo (real sudo: $real_sudo)."
