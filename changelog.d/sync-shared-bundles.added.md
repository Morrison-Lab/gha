- **`bundles` and `skip-files` inputs on `sync-shared-fragments.yml`**.
  A bundle is a list of shared files kept in gha, in `vendor-shared-files/bundles/`,
  so a file added to it reaches every site that names the bundle, with no edit in the site.
  Two ship: `notes-site` and `dependency-graph`.
  One run can now copy from several repositories:
  a bundle row names its own, and a `dest-files` source can be `owner/name:path`.
  Callers that set neither input keep the same files and the same manifest
  ([gha#3009](https://github.com/Morrison-Lab/gha/issues/3009)).
