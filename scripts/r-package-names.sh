#!/usr/bin/env bash
# Print the package name of each pak spec on standard input, one per line.
# add-code-link-packages.sh and hold-back-packages.sh read names with it.
#
# The bare package name of a pak spec:
# - `name=spec` names the package before the `=`;
# - otherwise drop a pak parameter (`?source`), then a `type::` prefix, then
#   an `@ref` (which may hold a slash, so it goes before the repository prefix);
# - a GitHub `owner/repo[/subdir]` names `repo`;
# - a URL or a local path names its last segment, after dropping a GitHub
#   `/archive/...` tail;
# - then drop a `.git` suffix and an archive's `_version.ext` or `.ext`.
set -euo pipefail

sed -E '
  /^[A-Za-z0-9.]+=/ { s/=.*$//; b; }
  s/[?].*$//
  s/^[A-Za-z]+:://
  /:\/\// ! {
    /^[^.\/~][^\/]*\// {
      s/@.*$//
      s#^[^/]*/##
      s#/.*$##
      b ext
    }
  }
  s/@.*$//
  s#/archive/.*$##
  s#/+$##
  s#^.*/##
  :ext
  s/\.git$//
  s/_[0-9][^_]*\.(tar\.gz|tgz|tar\.bz2|tar\.xz|zip)$//
  s/\.(tar\.gz|tgz|tar\.bz2|tar\.xz|zip)$//
'
