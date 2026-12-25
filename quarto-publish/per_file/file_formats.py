"""The Quarto formats that write one document file beside a page's html."""

# Formats whose output file cannot take the place of a page's html.
FILE_FORMATS = {"pdf", "typst", "docx", "odt", "pptx", "epub"}

# Typst writes a PDF.
FILE_SUFFIXES = {".pdf", ".docx", ".odt", ".pptx", ".epub"}
