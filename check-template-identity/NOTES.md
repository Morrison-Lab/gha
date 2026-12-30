# Notes: `check-template-identity`

## Design

- `check-template-identity/` (Python, stdlib only, gha#2154, for qwt#207) fails a repository made from a template
  while the files it names still hold the template's repository URL, Pages URL, or a literal listed in `strings`.
  The template ships the caller, so each new repository runs it.
  Where `repository` equals `template`, it passes with a notice.
  It is whole-tree like `check-search-shortcut`, because a value nobody changed is on no line a diff adds,
  and it exits 2 when no tracked file matches `files`, whatever `fail` says.
  A match that is part of a longer name on either side (`<name>-fork`, `my-<owner>.github.io`) does not count,
  and `check-template-identity: allow: <reason>` on a line keeps a credit link.
  It also reports a `site-url:` or `repo-url:` that names another repository,
  because itds (named `ids` before) published a sitemap of `/ids/` addresses that answer 404 (seen 2026-12-29).
  A line that already holds the template's value gets one finding, not two.
  The defaults read `man/*.Rd` too, and read `CLAUDE.md` and the other files in `prose-files` for the `strings` literals only:
  vcods and lads, both made from qwt, kept the template's title in the package help page and in `CLAUDE.md` for almost three weeks (December 2026).
  `prose-files` skips the template's addresses because a derived repository's instructions often credit the template by link.
  `README.md` is not in the default, because the one in itds rightly credits the "Quarto website template" by name.
  It takes its file listing and flag reader from `check-common/diffscope.py`, so keep `check-common` beside it.
  Its env vars use the `CTI_` prefix.

## Tests

`check-template-identity/tests/test_check_template_identity.py` is a pytest suite over
the derived needles, the flagged lines (either URL, any case, or a listed literal),
the addresses of another repository in `site-url:` and `repo-url:`,
the unflagged ones (another repository in any other key, a longer name, and the allow comment, whose reason is required),
and `main()` in throwaway git repos: its blocking default, its warn mode, the skip in the template,
the error when no file matches, the files read for `strings` only, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `template-identity` job in `_selftest.yml`, followed by real
`uses: ./check-template-identity` calls over a staged config file.
