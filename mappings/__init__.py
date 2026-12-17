"""CSS Loader's class mappings: which class every theme-facing name has in each Steam client version.

The data lives in the repo root:
  builds/<branch>/<version>.json   one file per Steam client version: module chain -> readable key -> class
  chains.json                      every module chain: its id, readable name and first version, in output order
  tables/<build>.json              for module builds, the old class -> new class table they were derived from
  ignore.json, legacy/             carried over unchanged from the old pipeline

Run `python3 -m mappings --help`. The modules:
  builds.py    read and write the data above
  steam.py     find, download and unpack Steam's UI from Valve's CDN
  webpack.py   read a webpack build's class-name modules straight from its JS
  carry.py     carry every chain from the previous build to a new one
  emit.py      build mappings.json, beta.json and stable.json
  verify.py    check what CSS Loader would resolve against a build's CSS
  esm/         the CSS matcher for Steam's ES-module builds
"""
