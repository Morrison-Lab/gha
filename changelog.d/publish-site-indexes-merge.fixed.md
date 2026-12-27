- **`quarto-publish`**: a publish with a `formats` list keeps every pass's `sitemap.xml` and `llms.txt` entries and joins them after the last pass, instead of keeping only the last format's pages (#2875).
  Before, `formats: 'html revealjs docx'` published a site map of slide decks and an empty `llms.txt`.
