#!/bin/bash
# Rebuild the served files from main and publish them, like update-mappings.sh, but this copy does not have to live in
# the repo. Keep it anywhere (e.g. ~/cronscripts) and give it the repo checkout and the folder to publish into:
#   3 0 * * * /home/mudkip/cronscripts/update-mappings-from-outside.sh /home/mudkip/CSSLoader-Mappings /home/docker/nginx-proxy-manager/public
# The checkout is reset to what is on GitHub first: local changes and untracked files in it are deleted.
set -euo pipefail
usage="usage: update-mappings-from-outside.sh REPO_DIR OUT_DIR"
repo="${1:?$usage}"
out="${2:?$usage}"

if [ ! -d "$out" ]; then
    echo "not a folder: $out" >&2
    exit 1
fi
out="$(cd "$out" && pwd)"

cd "$repo"
# git clean deletes every untracked file, so make sure this really is the mappings checkout before running it.
if [ ! -e .git ] || [ ! -f mappings/__main__.py ]; then
    echo "not a CSSLoader-Mappings checkout: $repo" >&2
    exit 1
fi

git clean -xdf
git restore .
git pull --ff-only
python3 -m mappings emit --out out
cp out/mappings.json out/beta.json out/stable.json "$out/"
