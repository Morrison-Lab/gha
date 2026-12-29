#!/bin/sh
# Print a file for lychee to read, so that a Quarto or R Markdown source holds
# no Markdown syntax. lychee runs this as its --preprocess command.
#
# From 0.25.0, lychee parses a .qmd and an .Rmd as Markdown (gha#3136).
# It then resolves each relative link from the file's own directory, which is
# wrong for a file that a page in another directory includes, and it skips the
# links in math, such as \href{https://...}{...} beside a derivation step.
# Escaping every punctuation mark leaves only text, in which lychee finds each
# full web address, as it did before 0.25.0.
# check-quarto-links checks the relative links.
#
# Each line keeps its number, which the report and the diff scope use.

# lychee skips a file that is not UTF-8 when it reads the file itself, but
# reports an error when a preprocessor prints one. Printing nothing skips it.
if [ -r "$1" ] && command -v iconv > /dev/null && ! iconv -f UTF-8 -t UTF-8 "$1" > /dev/null 2>&1; then
  exit 0
fi

case "$1" in
  *.[Qq][Mm][Dd] | *.[Rr][Mm][Dd])
    # Four leading spaces would start a code block.
    # In the C locale, only ASCII marks count: Markdown can escape no others.
    LC_ALL=C exec sed -e 's/^[[:space:]]*//' -e 's/[[:punct:]]/\\&/g' -- "$1"
    ;;
  *)
    exec cat -- "$1"
    ;;
esac
