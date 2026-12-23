- **`check-csv-width`**
  (`check-csv-width.yml`): flags a row of a changed CSV file
  whose field count differs from the header's (#1801).
  It reads the CSV files a pull request changes, and fails by default.
  `content-checks` runs it.
