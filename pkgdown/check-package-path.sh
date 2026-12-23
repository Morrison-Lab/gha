#!/usr/bin/env bash
# Check the inputs of the pkgdown action before any setup, and write the
# `package` and `site` outputs. The path goes on a cluster job's command line,
# so only plain characters are allowed in it.
#
# Env: PKG_PATH, CLUSTER, IMAGE, GITHUB_OUTPUT
set -euo pipefail

pkg="${PKG_PATH%/}"
pkg="${pkg#./}"
pkg="${pkg:-.}"
if [[ ! "$pkg" =~ ^[A-Za-z0-9._][A-Za-z0-9._/-]*$ || "/$pkg/" == */../* ]]; then
  echo "::error::path '$PKG_PATH' must be a directory inside the checkout, with only letters, digits, '.', '_', '-' and '/' in it."
  exit 1
fi
if [ ! -f "$pkg/DESCRIPTION" ]; then
  echo "::error::'$pkg' holds no DESCRIPTION, so it is not an R package."
  exit 1
fi
if [ "$CLUSTER" = true ] && [ -z "$IMAGE" ]; then
  echo "::error::A build on the cluster needs an image with R and pkgdown in it: set cluster-image or cluster-image-file, or the CI_CLUSTER_RPKG_IMAGE variable."
  exit 1
fi
if [ "$pkg" = . ]; then site=docs; else site="$pkg/docs"; fi
printf 'package=%s\nsite=%s\n' "$pkg" "$site" >> "$GITHUB_OUTPUT"
