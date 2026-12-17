#!/usr/bin/env bash
# Snapshot the Steam UI build running on a Steam Deck: its class dump plus a copy of its steamui folder.
#
#   tools/deck/snapshot.sh deck@192.168.1.20 ~/steam-dumps
#
# Writes <out>/<client version>-<stable|beta>/ with <version>.<branch>.json, steamui/ and package/beta.
# Run it once on stable before switching the Deck to beta: switching overwrites the stable files.
#
# Needs SSH key login to the Deck (ssh-copy-id), Steam's debugger turned on (Decky's installer does that), the
# Deck in Game Mode, and Node 22 or newer here. On the module build, Decky's prerelease (@decky/ui 5) must be
# running, because the dump comes from its classModuleMap.
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "usage: $0 <user@deck-host> <output folder>" >&2
  exit 2
fi
host="$1"
out_root="$2"
here="$(cd "$(dirname "$0")" && pwd)"
port="${CDP_PORT:-18080}"
ssh_opts=(-o BatchMode=yes -o ConnectTimeout=10)

info="$(ssh "${ssh_opts[@]}" "$host" '
  branch=$(cat ~/.steam/steam/package/beta 2>/dev/null || echo steamdeck_stable)
  version=$(grep -o "Client version: [0-9]*" ~/.steam/steam/logs/console_log.txt | tail -1 | grep -o "[0-9]*$")
  modules=$(grep -c "type=\"module\"" ~/.steam/steam/steamui/index.html || true)
  echo "$branch $version $modules"')"
read -r branch version modules <<<"$info"

if [ -z "${version:-}" ]; then
  echo "could not read the client version from ~/.steam/steam/logs/console_log.txt on $host" >&2
  exit 1
fi
kind=beta
[ "$branch" = "steamdeck_stable" ] && kind=stable
build=webpack
[ "${modules:-0}" != "0" ] && build=module
dir="$out_root/$version-$kind"
mkdir -p "$dir"
echo "$host: branch $branch, client version $version, $build build -> $dir"

socket="$(mktemp -u "${TMPDIR:-/tmp}/deck-cdp.XXXXXX")"
ssh "${ssh_opts[@]}" -M -S "$socket" -fN -o ExitOnForwardFailure=yes -L "$port:localhost:8080" "$host"
trap 'ssh -S "$socket" -O exit "$host" 2>/dev/null || true' EXIT

dump_js="$here/dump-webpack-classmap.js"
[ "$build" = module ] && dump_js="$here/dump-dfl-classmap.js"
node "$here/cdp-eval.mjs" "$port" SharedJSContext "$dump_js" "$dir/$version.$kind.json"

echo "copying steamui (100-250 MB)..."
ssh "${ssh_opts[@]}" "$host" 'cd ~/.steam/steam && tar czf - steamui package/beta' | tar xzf - -C "$dir"
echo "done: $dir"
