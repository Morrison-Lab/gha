- `check-derivations` fails a step that applies a definition unless it cites it as "definition of" the term, links the definition, and writes it in the form the definition gives, such as the variance through the squared deviation `\devn` rather than straight to a squared difference (Morrison-Lab/lds#3581).
  A rule's glyphs are inferred from its rewrite, or listed as `glyphs`, and a rule with `restates` names the definition it states in another form.
  The bundled bias, squared error, and squared estimation error definitions now rewrite to their glyph forms (estimation error and prediction error), as sds defines them.
  A sidecar's `definition-exempt` list, pinned like `expect-fail`, holds steps written before the rule, so existing content needs no sweep.
