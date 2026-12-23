- **`check-page-length` no longer flags a long page when an include's path is only written another way** (#2685).
  An include line that gains a leading `/`, or names the same file by any other path, adds nothing to the page.
  Including a file a second time, or naming a different file, is still flagged.
