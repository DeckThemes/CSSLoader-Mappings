# CSSLoader-Mappings
Internal css mappings to translate css from older Steam clients to new ones

Steam renames its CSS classes on most updates. Themes refer to Steam's classes by a name that doesn't change
(`gamepaddialog_Field`, `_<chain>_Field`) or by a class from the version they were written on. CSS Loader rewrites
those to the classes of the client it runs on, using the files built from this repo.

## Adding a new Steam version

```bash
python3 -m mappings update     # finds Valve's current stable and beta builds, adds any that are new
python3 -m mappings verify beta/<version>
```

Then commit `builds/`, `chains.json` and `tables/`. That's all: nobody needs a Steam Deck, and nothing is dumped by
hand. `update` downloads the build's UI files from Valve's CDN, carries every module chain over from the previous
build, and prints a report of what changed. The [update workflow](.github/workflows/update.yml) does the same every
hour and opens a pull request with that report, so in practice adding a version means reviewing and merging that PR.

## What gets built

The DeckThemes server runs `update-mappings.sh` every day: it pulls `main`, runs `python3 -m mappings emit`, and
copies the three files from `out/` to the web root. Nothing generated is committed.

| File | Served at api.deckthemes.com as | Read by |
| --- | --- | --- |
| `mappings.json` | the same name | CSS Loader 2.2, the Discord mapping bot |
| `beta.json`, `stable.json` | the same names | CSS Loader 2.1.x, picked by Steam branch |

`python3 -m mappings emit` writes all three to `out/` (or `--out DIR`).

- **`mappings.json`**: `versions` (client version → `stable`/`beta`) and `module_mappings` (chain → `name`, `ids`,
  `classname_mappings` of key → version → class). A client takes, for each key, the value for the closest version
  at or below its own, on its own branch.
- **`beta.json` / `stable.json`**: `{"<chain>_<key>": ["_<chain>_<key>", "<name>_<key>", other classes..., current class]}`.
  Every entry in a list maps to the last one, which is the newest class of that branch.

## Repository layout

| Path | What it is |
| --- | --- |
| `builds/<branch>/<version>.json` | One file per Steam client version: for every module chain, the module's id in that build and its `{readable key: class}`. One module per line, so a PR diff reads module by module. |
| `chains.json` | Every module chain: its id (what themes use in `_<chain>_<key>`), its readable name if it has one, and the version it first appeared in. The order is the output order. |
| `tables/<CLSTAMP>.json` | For module builds: every old class's new name, with the evidence for each match. |
| `ignore.json` | Keys copied into each module's `ignore_webpack_keys`. |
| `legacy/` | `beta.orig.json`, the older uuid-list translations merged into every output. `stable.orig.json` is not read. |
| `mappings/` | The code (below). |
| `update-mappings.sh` | The server's daily job: pull, emit, copy to the web root. |
| `tools/deck/` | Copy a build from a Steam Deck over SSH, for builds Valve's CDN doesn't have. |
| `tests/` | `python3 -m unittest discover -s tests -t .` |

Python 3.9 or newer, standard library only. `tools/deck/` also needs Node 22 or newer.

## How `update` carries chains to a new build

A *chain* is one CSS module followed across Steam versions. Each new build is carried from its *parent*: the
previous build of its branch, or the newest stable build for a branch's first build.

- **Webpack builds** (every stable client so far): the class-name modules are read straight from the build's JS
  (`mappings/webpack.py`), including modules in chunks a running client never loads. Each module takes the chain
  of the parent module with the same id, else the parent module sharing most of its keys (at least 80%; unchanged
  classes break ties), else the same id in the other branch's newest build, else a new chain.
- **Module builds** (the Steam beta since November 2026): Steam's ES-module build renamed every class and no
  longer exposes most class-name objects. `mappings/esm/` finds each parent class's new name by comparing the two
  builds' compiled CSS, and the parent's modules are translated class by class. The table is saved in `tables/`.

| Stage | Evidence |
| --- | --- |
| identity | the same class name in both builds (readable names, and every class between two module builds) |
| js | class-name objects still in the new build's JS, joined to the parent by readable key |
| unique | a signature (selector shapes + normalized declarations) that belongs to exactly one class on each side |
| neighbour | classes between two matched ones keep their order: by signature within the gap, then by position |
| ties | classes that stay indistinguishable; written as their first candidate |
| keyframes | the class with the same name (CSS modules hash both alike), then `@keyframes` bodies and order |

For stable 1794536281 → beta 1795048523 that matched 95.7% of renamed classes and translated 95.9% of the keys
that point at one. Of the 1,470 pairs the beta's own dump proves, 1,456 are matched, all of them correctly.
Between two module builds Valve has so far renamed nothing, so most of the work there is the identity stage.

## Commands

```bash
python3 -m mappings update [--branch beta]           # add Valve's current builds that are new
python3 -m mappings update --steamui DIR --branch beta --version V [--new-dump DUMP.json]
python3 -m mappings emit [--out DIR]                 # write the three files
python3 -m mappings verify beta/1797035034           # what CSS Loader resolves, checked against that build's CSS
python3 -m mappings explain gamepaddialog_Field_S-_La   # a theme name's or a class's history
python3 -m mappings cache add beta/1795048523 DIR    # a steamui folder for a build Valve's CDN can't provide
```

`verify` stays well under 100% even when everything is right, because many keys are classes with no CSS rules of
their own. Compare it with the other branch, or with the numbers before a change.

### Fixing a bad match

Builds are plain data. If a module ended up in the wrong chain, or a class matched wrongly, edit that build's file
(move the module's line under the right chain id, or fix the class) and commit it. `explain` shows where a name or
class appears in every version.

### Builds Valve's CDN doesn't list

`update` reads Valve's Windows manifests (`steam_client_win64`, `steam_client_publicbeta_win64`); their UI package is
byte-identical to a Deck's on the same version, and Valve keeps old packages, so any build added this way can be
downloaded again later. For a build only shipped to SteamOS, copy it from a Deck with
`tools/deck/snapshot.sh deck@<ip> ~/steam-dumps`, then `update --steamui ~/steam-dumps/<version>-beta/steamui --branch beta --version <version>`.

## History

Until December 2026 this repo stored one "Save Mappings" dump per version in `webpack/`, and
`webpack_id_mappings.py` re-chained the whole history on every run, with hand-fixes in `webpack-mappings/`. That
history was converted once into `builds/` and `chains.json`; the three outputs were checked to be byte-identical
to what the old scripts produced from the same data. The server ran the three old scripts by name; it now runs
`update-mappings.sh`.

<details>
<summary>Older notes</summary>

### Format:

```json
{
    "id": [
        "1",
        "2",
        "3"
    ]
}
```

- id: A randomly generated uuid. Currently serves no use.
- 1,2,3: The Steam classnames to map. All previous entries in the list will be mapped to the latest entry in the list.

### Updating translations (Webpack)

```js
// There are three localization classes, ranging from 1000-8000 keys of UI strings
const withoutLocalizationClasses = DFL.classMap.filter((module) => Object.keys(module).length < 1000)

const allClasses = withoutLocalizationClasses.map((module) => {
    let filteredModule = {}
    Object.entries(module).forEach(([propertyName, value]) => {
      // Filter out things that start with a number (eg: Breakpoints like 800px)
      // I have confirmed the new classes don't start with numbers
      if (isNaN(value.charAt(0))) {
        filteredModule[propertyName] = value;
      }
    })
    return filteredModule;
}).filter((module) => {
    // Some modules will be empty after the filtering, remove those
    return Object.keys(module).length > 0;
});

const mappings = allClasses.reduce((acc, cur) => {
    Object.entries(cur).forEach(([property, value]) => {
        if (acc[property]) {
            acc[property].push(value)
        } else {
            acc[property] = [value]   
        }
    })
    return acc
}, {})
```

+ webpack_mappings.py

</details>
