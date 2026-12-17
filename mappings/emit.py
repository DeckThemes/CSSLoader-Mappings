"""Build the files CSS Loader downloads, from the builds and chains in the repo.

  mappings.json            read by CSS Loader 2.2 (css_mappings.py) and the Discord bot
  beta.json, stable.json   the legacy list format; read by CSS Loader 2.1.x (css_inject.py)

This is a port of the old classname_mappings.py and backport_classname_mappings.py. The logic, including the
order things are visited in, is kept as it was, because CSS Loader resolves conflicts by order: when two chains
map the same old class to different new ones, the later chain wins.

One Steam version can be on both branches (the beta is the stable release until the next beta). mappings.json
has room for one branch per version, so such a version is listed as stable there; see _ChainMapping.to_dict for
how beta clients still get its classes.
"""
from __future__ import annotations
import datetime
import json
import re

from .builds import BRANCHES, Build


def version_branches(builds: list[Build]) -> dict[str, list[str]]:
    """version -> the branches that shipped it, stable first; versions oldest to newest."""
    found: dict[str, set[str]] = {}
    for build in sorted(builds, key=lambda b: int(b.version)):
        found.setdefault(build.version, set()).add(build.branch)
    return {version: [b for b in BRANCHES if b in branches] for version, branches in found.items()}


def _one_build_per_version(builds: list[Build]) -> list[Build]:
    """A version on both branches has a build file under each. They must say the same thing: only one is read."""
    by_version: dict[str, Build] = {}
    for build in builds:
        first = by_version.setdefault(build.version, build)
        if first.modules != build.modules:
            raise SystemExit(f"{first.key} and {build.key} are the same Steam version but list different classes")
    return list(by_version.values())


def _skipped(value) -> bool:
    """Values a chain never maps, judged on its first version: empty, starting with a digit (breakpoints such as
    800px), or containing a space (localization strings)."""
    return not isinstance(value, str) or len(value) <= 0 or value[0].isnumeric() or " " in value


class _ChainMapping:
    """One chain's per-key history, as classname_mappings.py's ModuleMapping built it."""

    def __init__(self, chain: dict, versions: list[tuple[str, object]], ignore: list[str]):
        self.id = chain["chain"]
        self.name = chain.get("name")
        self.ids = {version: module.id for version, module in versions}
        self.mappings: dict[str, dict[str, str]] = {}
        self.ignore_keys: list[str] = []
        self.valid = True

        first = versions[0][1].classes
        if len(first) >= 1000:
            self.valid = False
            return
        skip = {key for key, value in first.items() if _skipped(value)}
        self.ignore_keys = [key for key in ignore if key in first]
        if len(skip) == len(first):
            self.valid = False
            return
        for version, module in versions:
            for key, value in module.classes.items():
                if key in skip:
                    continue
                self.mappings.setdefault(key, {})[version] = value

    def to_dict(self, branches: dict[str, list[str]]) -> dict:
        flattened = {}
        for key, history in self.mappings.items():
            ordered = sorted(history.items(), key=lambda item: int(item[0]))
            # Keep a version only when its value changed, per branch: CSS Loader resolves a client against its own
            # branch's versions, so a value first seen on beta still needs a stable entry, or stable clients fall
            # back to the newest value, which can be a class only the beta has.
            #
            # A version on both branches is listed as stable. A beta client on exactly that version reads its
            # entry directly, so the entry is kept when the value is new to either branch. A beta client on a
            # later version never sees it (CSS Loader skips other branches' versions when it looks back), so it
            # only counts as the previous value for stable.
            last_by_branch: dict[str, str] = {}
            kept = {}
            for version, value in ordered:
                members = branches.get(version, ["legacy"])
                if any(last_by_branch.get(branch) != value for branch in members):
                    kept[version] = value
                last_by_branch[members[0]] = value
            flattened[key] = kept
        return {"name": self.name, "ids": self.ids, "classname_mappings": flattened, "ignore_webpack_keys": self.ignore_keys}


def _chain_versions(chain: dict, by_chain: dict[str, list[Build]]) -> list[tuple[str, object]]:
    """The chain's builds: its first version, then the rest oldest to newest (the order the old chaining added them)."""
    builds = by_chain.get(chain["chain"], [])
    first = [b for b in builds if b.version == chain["first"]]
    rest = sorted((b for b in builds if b.version != chain["first"]), key=lambda b: int(b.version))
    return [(b.version, b.modules[chain["chain"]]) for b in first + rest]


def classname_mappings(builds: list[Build], chains: list[dict], ignore: list[str], legacy: dict,
                       generated: str | None = None, log=print) -> dict:
    branches = version_branches(builds)
    by_chain: dict[str, list[Build]] = {}
    for build in _one_build_per_version(builds):
        for chain_id in build.modules:
            by_chain.setdefault(chain_id, []).append(build)

    mappings = []
    for chain in chains:
        versions = _chain_versions(chain, by_chain)
        if versions:
            mappings.append(_ChainMapping(chain, versions, ignore))
    valid = [m for m in mappings if m.valid]

    # Fold the pre-dump translations (legacy/beta.orig.json) into the first chain that already knows one of them:
    # the first chain in order, and within it the first key, whose history holds the newest class of the list
    # that any history holds. An index of class -> (chain position, key position) replaces the old full scan.
    histories = [list(m.mappings.values()) for m in valid]
    where: dict[str, list[tuple[int, int]]] = {}
    for mi, chain_histories in enumerate(histories):
        for ki, history in enumerate(chain_histories):
            for value in history.values():
                where.setdefault(value, []).append((mi, ki))
    for items in legacy.values():
        for old_class in items[::-1]:
            if old_class not in where:
                continue
            mi, ki = min(where[old_class])
            history = histories[mi][ki]
            n = 0
            for item in [x for x in items if x not in history.values()]:
                while str(n) in history:
                    n += 1
                history[str(n)] = item
                where.setdefault(item, []).append((mi, ki))
            break
        else:
            log(f"{items} had no matches")

    return {
        "versions": {version: members[0] for version, members in branches.items()},
        "module_mappings": {m.id: m.to_dict(branches) for m in valid},
        "generated": generated or datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


# ---------- legacy beta.json / stable.json ----------

_TIE = re.compile(r"^[\w-]{11,12}-( [\w-]{11,12}-)+$")


def _legacy_value(value: str) -> str:
    # A tie ("a- b-") means any of these classes. CSS Loader 2.1.x puts a dot in front of every value, so it would
    # write ".a- b-", a descendant selector. It gets the first class instead.
    return value.split(" ")[0] if _TIE.match(value) else value


def legacy_lists(data: dict, version: int, branch: str, branches: dict[str, list[str]]) -> dict[str, list[str]]:
    """{"<chain>_<key>": ["_<chain>_<key>", "<name>_<key>", other classes..., current class]} for one client
    version. Every entry maps to the last one. Port of backport_classname_mappings.py, with one fix: the current
    class is the newest one of the client's own branch. The old script took the newest of either branch, so a
    stable build added after a module-build beta would have pointed stable clients at beta-only classes.

    branches is version_branches(): a version on both branches is the client's own whichever branch it is on."""
    final: dict[str, list[str]] = {}
    for chain_id, module in data["module_mappings"].items():
        name = module["name"] if module["name"] is not None else f"_{chain_id}"
        for key, history in module["classname_mappings"].items():
            entry = final.setdefault(f"{chain_id}_{key}", [])
            for alias in (f"_{chain_id}_{key}", f"{name}_{key}"):
                if alias not in entry:
                    entry.append(alias)
            items = [(v, _legacy_value(c)) for v, c in sorted(history.items(), key=lambda x: int(x[0]))]
            upto = [(v, c) for v, c in items if int(v) <= version]
            own = [c for v, c in upto if branch in branches.get(v, ())]
            target = own[-1] if own else (upto[-1][1] if upto else items[-1][1])
            for _, c in upto + [(v, c) for v, c in items if int(v) > version]:
                if c not in entry and c != target:
                    entry.append(c)
            if target in entry:
                entry.remove(target)
            entry.append(target)
    return final


def latest_versions(branches: dict[str, list[str]]) -> dict[str, int]:
    """The newest version each branch has shipped; branches is version_branches()."""
    newest: dict[str, int] = {}
    for version, members in branches.items():
        for branch in members:
            newest[branch] = max(newest.get(branch, 0), int(version))
    return {branch: newest[branch] for branch in ("beta", "stable") if branch in newest}


def write_json(path: str, value):
    with open(path, "w") as fp:
        json.dump(value, fp)
