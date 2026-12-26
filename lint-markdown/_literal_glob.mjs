// The glob for one file name, for a `markdownlint-cli2` argument.
//
// `markdownlint-cli2` reads each argument as a glob, so `notes (1).md` matched
// nothing (gha#2916). Its literal-path prefix, a colon, is no way out: the
// caller's `ignores` then stop applying. A backslash before each character is
// no way out either: the libraries under it disagree on which ones they undo,
// so files in `c++/` went missing.
//
// So every ASCII punctuation mark goes in a character class of its own, except
// `-`, `.`, `/`, and `_`, which mean nothing in a glob. Don't list only the
// marks that look special: `[#]+` means "one or more `#`", so `C#+.md` needs a
// class for its `+` too. Four marks mean something else inside a class, so a
// quotation mark goes before them. The glob for `!a.md` then also matches
// `"a.md`, and nothing else.
//
// A name with a backslash has no such glob, so the caller leaves it out.
const CLASSES = { '!': '["!]', '^': '["^]', '[': '["\\[]', ']': '["\\]]' };

export function literalGlob(name) {
  return name.replace(/[!-,:-@[\]^`{-~]/g, (character) => CLASSES[character] ?? `[${character}]`);
}
