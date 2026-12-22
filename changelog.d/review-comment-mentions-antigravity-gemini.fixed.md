- `antigravity-review` and `gemini-code-review`: a review comment no longer notifies strangers.
  `antigravity-review` puts each `@name` outside code into a code element before it posts, as the Claude and OpenCode reviews do.
  Gemini posts its own comments, so its prompt asks for code spans instead
  ([#2666](https://github.com/Morrison-Lab/gha/issues/2666)).
- `quote-mentions`: finds a name in a backtick span that GitHub shows as plain text,
  under a lone `<hr>` or `<br>` or across two cells of a table.
  It no longer changes a link target such as `node_modules/@types/node`, or an indented code block.
