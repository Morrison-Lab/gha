- **`check-accessibility` now also strips the other-formats preview banner**
  (#2843).
  The qwt-based sites' `add-page-banners.py` puts two banners on a pull
  request's preview pages.
  Only `.preview-changes-banner` was removed before axe ran.
  The second, `.preview-page-formats-banner`, was reported as new
  `color-contrast` violations that the published site never has.
  It now joins the `remove-selectors` default, and the fixture carries it.
