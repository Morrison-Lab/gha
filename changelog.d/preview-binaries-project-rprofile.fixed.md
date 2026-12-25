- **`preview` downloads compiled R packages for a project that has its own `.Rprofile`**
  ([#2863](https://github.com/Morrison-Lab/gha/issues/2863)).
  The step that makes Posit Package Manager R's repository wrote only `~/.Rprofile`,
  which R skips when the working directory holds a `.Rprofile`,
  as the itds and acc sites do.
  Those previews compiled every R package from source.
  `scripts/prefer-posit-binaries.sh` now also sets it in the site profile that `R_PROFILE` names.
