- **`incremental-xref-index-command` input on `preview.yml` and the `preview` composite** (gha#2143).
  A site can resolve its links through an index of the page each id lives on.
  When a PR moves an id to another page, an incremental preview now also renders the pages that refer to that id.
  Before this, those pages kept their old links in the preview.
  The command writes a fresh index, and the preview compares it with the cached one, `.quarto/site-xrefs.json` by default (`incremental-xref-index`).
