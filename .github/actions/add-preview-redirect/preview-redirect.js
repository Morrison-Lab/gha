// GitHub Pages serves 404.html for any missing path under the site. A missing
// path inside a PR preview goes to the same path on the main site: the preview
// is removed when its PR closes, and links to it stay in PRs and issues.
// A path the main site lacks too then shows this 404 page.
(function () {
  var m = location.pathname.match(/^((?:\/[^\/]+)?)\/pr-preview\/pr-\d+(\/.*)?$/);
  if (!m) return;
  location.replace(m[1] + (m[2] || "/") + location.search + location.hash);
})();
