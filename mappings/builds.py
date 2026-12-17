"""The repository's data: one file per Steam client version, and the registry of module chains.

A *chain* is one CSS module followed across Steam versions. Its id (8 characters, e.g. T8kX7Odg) is what themes
use in `_<chain id>_<key>`, and its readable name, when it has one, in `<name>_<key>`. Each build file lists, for
every chain present in that version, the module's id inside that build and its {readable key: class} object.
"""
from __future__ import annotations
import json
import os
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRANCHES = ("stable", "beta")


@dataclass
class Module:
    id: str | None              # the module's id inside its build; CSS Loader's unminify view looks modules up by it
    classes: dict[str, str]     # readable key -> class (also breakpoints such as "800px", which pass through)


@dataclass
class Build:
    version: str                # Steam's client version, e.g. 1794536281 ("Client version:" in console_log.txt)
    branch: str                 # "stable" or "beta"
    modules: dict[str, Module]  # chain id -> module, in chain order
    kind: str = "webpack"       # "webpack" or "module" (Steam's ES-module build)
    clstamp: str | None = None  # Steam's build id from steamui/index.html, when known
    parent: str | None = None   # the build this one was carried from, "<branch>/<version>"
    package: dict | None = None  # Valve's steamui_websrc_all package: {"file", "sha256"}, when known
    source: str = ""            # how the classes were obtained, in words

    @property
    def key(self) -> str:
        return f"{self.branch}/{self.version}"


@dataclass
class Repo:
    """Paths of one checkout. MAPPINGS_ROOT points it elsewhere (the tests use a temporary folder)."""
    root: str = field(default_factory=lambda: os.environ.get("MAPPINGS_ROOT") or ROOT)

    @property
    def builds_dir(self) -> str:
        return os.path.join(self.root, "builds")

    @property
    def chains_path(self) -> str:
        return os.path.join(self.root, "chains.json")

    @property
    def tables_dir(self) -> str:
        return os.path.join(self.root, "tables")

    @property
    def legacy_path(self) -> str:
        return os.path.join(self.root, "legacy", "beta.orig.json")

    @property
    def ignore_path(self) -> str:
        return os.path.join(self.root, "ignore.json")

    @property
    def cache_dir(self) -> str:
        return os.environ.get("MAPPINGS_CACHE") or os.path.join(self.root, ".cache")

    def build_path(self, branch: str, version: str) -> str:
        return os.path.join(self.builds_dir, branch, f"{version}.json")

    # ---------- builds ----------

    def load_builds(self) -> list[Build]:
        builds = []
        for branch in BRANCHES:
            folder = os.path.join(self.builds_dir, branch)
            if not os.path.isdir(folder):
                continue
            for name in os.listdir(folder):
                if name.endswith(".json"):
                    builds.append(load_build(os.path.join(folder, name)))
        return sorted(builds, key=lambda b: int(b.version))

    def save_build(self, build: Build):
        path = self.build_path(build.branch, build.version)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fp:
            fp.write(dumps_build(build))

    # ---------- chains ----------

    def load_chains(self) -> list[dict]:
        if not os.path.exists(self.chains_path):
            return []
        with open(self.chains_path, encoding="utf-8") as fp:
            return json.load(fp)

    def save_chains(self, chains: list[dict]):
        with open(self.chains_path, "w", encoding="utf-8") as fp:
            fp.write("[\n" + ",\n".join(" " + json.dumps(c, ensure_ascii=False) for c in chains) + "\n]\n")

    def load_json(self, path: str, default):
        if not os.path.exists(path):
            return default
        with open(path, encoding="utf-8") as fp:
            return json.load(fp)


def load_build(path: str) -> Build:
    with open(path, encoding="utf-8") as fp:
        raw = json.load(fp)
    modules = {chain: Module(m.get("id"), m["classes"]) for chain, m in raw["modules"].items()}
    return Build(raw["version"], raw["branch"], modules, raw.get("kind", "webpack"), raw.get("clstamp"),
                 raw.get("parent"), raw.get("package"), raw.get("source", ""))


def dumps_build(build: Build) -> str:
    """One module per line, so a diff between two builds reads module by module."""
    head = {"version": build.version, "branch": build.branch, "kind": build.kind, "clstamp": build.clstamp,
            "parent": build.parent, "package": build.package, "source": build.source}
    lines = ["{"]
    lines += [f" {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}," for k, v in head.items()]
    lines.append(' "modules": {')
    items = list(build.modules.items())
    for i, (chain, module) in enumerate(items):
        body = json.dumps({"id": module.id, "classes": module.classes}, ensure_ascii=False)
        lines.append(f"  {json.dumps(chain)}: {body}{',' if i < len(items) - 1 else ''}")
    lines += [" }", "}", ""]
    return "\n".join(lines)


def parent_of(builds: list[Build], branch: str, version: str, kind: str = "webpack") -> Build | None:
    """The build a new one is carried from.

    A module build keeps its class names from one build to the next, whichever branch ships it, so it is carried
    from the newest earlier module build of either branch (a stable release is the beta before it, not the stable
    before it). Anything else is carried from the newest earlier build of its branch, or for a branch's first
    build, the newest earlier stable build."""
    earlier = [b for b in builds if int(b.version) < int(version)]
    if kind == "module":
        module_builds = [b for b in earlier if b.kind == "module"]
        if module_builds:
            newest = [b for b in module_builds if b.version == module_builds[-1].version]
            return next((b for b in newest if b.branch == branch), newest[-1])
    same = [b for b in earlier if b.branch == branch]
    if same:
        return same[-1]
    stable = [b for b in earlier if b.branch == "stable"]
    return stable[-1] if stable else None
