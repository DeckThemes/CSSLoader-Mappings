#!/bin/bash
# Rebuild the served files from main and publish them. Run daily on the DeckThemes server, e.g. from cron:
#   3 0 * * * /home/mudkip/CSSLoader-Mappings/update-mappings.sh /home/docker/nginx-proxy-manager/public
# The body is one block so bash reads all of it before `git pull` can replace this file.
{
set -euo pipefail
public="${1:?usage: update-mappings.sh PUBLIC_DIR}"
cd "$(dirname "$0")"
git clean -xdf
git restore .
git pull --ff-only
python3 -m mappings emit --out out
cp out/mappings.json out/beta.json out/stable.json "$public/"
exit
}
