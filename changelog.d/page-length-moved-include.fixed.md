- **`check-page-length` no longer flags a long page whose include only follows a moved file** (#2624).
  An added include line counts as unchanged when it differs from a deleted one only in the folder and the old file is gone.
