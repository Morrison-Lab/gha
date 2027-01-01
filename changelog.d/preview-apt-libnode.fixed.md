- **`preview`'s default `apt-packages` list installs on Ubuntu 26.04 runners**.
  It named `libnode109`, which 26.04 replaces with `libnode127`, so `apt-get` stopped the build.
  The list still has `libnode-dev`, which installs the version that the runner's Ubuntu ships.
