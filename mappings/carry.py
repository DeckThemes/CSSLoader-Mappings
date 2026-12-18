"""Carry every module chain from a build's parent to a new build.

Webpack builds: the new build's class-name modules are read from its JS (webpack.py) and each is given the chain
of the parent module with the same id, else the parent module sharing most of its keys, else the one parent module
that has all its classes unchanged, else a module with the same id in the other branch's newest build, else a new
chain. This is the old webpack_id_mappings.py logic, run once
per new build instead of over the whole history.

Module builds (Steam's ES-module UI): most class-name objects are gone, so each parent class is found in the new
build by matching the two builds' CSS (esm/), and the parent's modules are translated class by class.
"""
from __future__ import annotations
import base64
import datetime
import hashlib
import re
from dataclasses import dataclass, field

from . import steam
from .builds import Build, Module
from .esm import css as esm_css, js as esm_js, matcher as esm_matcher, report as esm_report
from .esm.matcher import HASHED_CLASS

# Share of the larger key set two modules must have in common to be the same module (old lib/utils.py: 0.8)
MATCH_LIMIT = 0.8


@dataclass
class Carried:
    modules: dict[str, Module]
    new_chains: list[dict] = field(default_factory=list)
    lost: list[str] = field(default_factory=list)          # parent chains with no module in the new build
    counts: dict = field(default_factory=dict)
    table: dict | None = None                               # module builds: old class -> new class, with evidence


def chain_id(version: str, module_id: str, is_beta: bool) -> str:
    """The id a chain gets when it first appears (same scheme as the old webpack_id_mappings.py)."""
    digest = hashlib.sha256(f"{version}:{module_id}:{'b' if is_beta else 's'}".encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().replace("-", "z").replace("_", "Z")[:8]


def overlap(a: dict, b: dict) -> float:
    """Keys of the larger module also in the smaller, over the larger's size (old lib/webpack.py)."""
    if not a or not b:
        return 0.0
    bigger, smaller = (a, b) if len(a) >= len(b) else (b, a)
    return sum(1 for k in bigger if k in smaller) / len(bigger)


def same_classes(a: dict, b: dict) -> float:
    """Like overlap, but a key only counts when its class is unchanged too. A webpack module that only moved keeps
    its class names, which tells apart near-identical modules (several 23-key transition modules, say)."""
    if not a or not b:
        return 0.0
    bigger, smaller = (a, b) if len(a) >= len(b) else (b, a)
    return sum(1 for k, v in bigger.items() if smaller.get(k) == v) / len(bigger)


# Fewest class names (not px/ms values) a module needs for keeps_all_classes to count it
KEPT_CLASSES_MIN = 5
_NOT_A_CLASS = re.compile(r"[\d.]+(?:px|ms|s|em|%)?")


def keeps_all_classes(new: dict, old: dict) -> bool:
    """Every class name of the new module is in the old one under the same key, and there are enough of them.
    Valve sometimes drops keys from a module (stable 1794536281 lost the ItemFocusAnim-* keyframes from the
    library, app details and other modules), which takes its key overlap under MATCH_LIMIT although no class changed."""
    names = {k: v for k, v in new.items() if not _NOT_A_CLASS.fullmatch(v)}
    return len(names) >= KEPT_CLASSES_MIN and all(old.get(k) == v for k, v in names.items())


def _ordered(modules: dict[str, Module], chain_order: list[str]) -> dict[str, Module]:
    rank = {c: i for i, c in enumerate(chain_order)}
    return dict(sorted(modules.items(), key=lambda item: rank.get(item[0], len(rank))))


def carry_webpack(parent: Build | None, other_head: Build | None, found: dict[str, dict[str, str]], version: str,
                  branch: str, chain_order: list[str]) -> Carried:
    parent_modules = parent.modules if parent else {}
    by_id = {m.id: c for c, m in parent_modules.items()}
    assigned: dict[str, str] = {}
    claimed: set[str] = set()

    def give(module_id, chain):
        assigned[module_id] = chain
        claimed.add(chain)

    for module_id in found:                                       # 1. same module id
        chain = by_id.get(module_id)
        if chain and chain not in claimed:
            give(module_id, chain)

    candidates = []                                               # 2. most shared keys (unchanged classes first)
    for module_id, classes in found.items():
        if module_id in assigned:
            continue
        scored = sorted((((same_classes(classes, m.classes), overlap(classes, m.classes)), c)
                         for c, m in parent_modules.items() if c not in claimed), reverse=True)
        scored = [s for s in scored if s[0][1] > MATCH_LIMIT]
        if scored:
            candidates.append((scored[0][0], module_id, scored))
    for _, module_id, scored in sorted(candidates, key=lambda x: x[0], reverse=True):
        for _, chain in scored:
            if chain not in claimed:
                give(module_id, chain)
                break

    for module_id, classes in found.items():                     # 2b. every class kept, some keys dropped
        if module_id in assigned:
            continue
        owners = [c for c, m in parent_modules.items() if c not in claimed and keeps_all_classes(classes, m.classes)]
        if len(owners) == 1:
            give(module_id, owners[0])

    other_by_id = {m.id: c for c, m in other_head.modules.items()} if other_head else {}
    for module_id in found:                                       # 3. same id in the other branch's newest build
        chain = other_by_id.get(module_id)
        if module_id not in assigned and chain and chain not in claimed:
            give(module_id, chain)

    new_chains = []
    for module_id in found:                                       # 4. a new chain
        if module_id not in assigned:
            chain = chain_id(version, module_id, branch == "beta")
            if chain in claimed or chain in parent_modules:
                raise ValueError(f"chain id collision for module {module_id}")
            give(module_id, chain)
            new_chains.append({"chain": chain, "name": None, "first": version})

    modules = {chain: Module(module_id, found[module_id]) for module_id, chain in assigned.items()}
    order = chain_order + [c["chain"] for c in new_chains]
    lost = [c for c in parent_modules if c not in modules]
    changed = sum(1 for c, m in modules.items() if c in parent_modules and parent_modules[c].classes != m.classes)
    return Carried(_ordered(modules, order), new_chains, lost,
                   {"modules": len(modules), "new chains": len(new_chains), "lost chains": len(lost),
                    "modules with changed classes": changed})


def translate_classes(classes: dict[str, str], table: dict, present: set[str], ties: str = "first"):
    """One module's {key: class} through a class table. Returns (translated, counts)."""
    mapped = {**table.get("keyframes", {}), **table["map"]}      # a name can be both; the class match wins
    multi = table.get("multi", {})
    out, counts = {}, {"translated": 0, "kept": 0, "ties": 0, "dropped": 0}
    for key, value in classes.items():
        if value in mapped:
            out[key] = mapped[value]
            counts["translated"] += 1
        elif value in multi and ties != "skip":
            out[key] = multi[value][0] if ties == "first" else " ".join(multi[value])
            counts["ties"] += 1
        elif value in present or not HASHED_CLASS.match(value):
            out[key] = value                                       # still exists, or not a class (800px, readable names)
            counts["kept"] += 1
        else:
            counts["dropped"] += 1                                 # renamed but not found: leave it out
    return out, counts


def _styles(steamui: str) -> esm_css.StyleIndex:
    files = esm_css.module_css_files(steamui) if steam.is_module_build(steamui) else esm_css.webpack_css_files(steamui)
    return esm_css.StyleIndex.from_files(files)


def carry_module(parent: Build, parent_steamui: str, new_steamui: str, new_dump: dict | None = None) -> Carried:
    old, new = _styles(parent_steamui), _styles(new_steamui)
    js_maps = esm_js.class_maps(new_steamui)
    old_dump = {chain: m.classes for chain, m in parent.modules.items()}
    result = esm_matcher.match(old, new, js_maps, old_dump, esm_js.class_constants(new_steamui))

    table = {
        "old_build": steam.clstamp(parent_steamui),
        "new_build": steam.clstamp(new_steamui),
        "parent": parent.key,
        "generated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "map": dict(sorted(result.map.items())),
        "multi": dict(sorted(result.multi.items())),
        "keyframes": dict(sorted(result.keyframes.items())),
        "source": dict(sorted(result.source.items())),
    }
    renamed = old.classes() - new.classes()
    checks = {"coverage": esm_report.dump_coverage(table, old_dump, renamed)}
    if new_dump:
        checks["new_dump"] = esm_report.check_proven(table["map"], esm_report.proven_pairs(new_dump, old_dump))
    table["checks"] = checks

    present = new.classes() | set(new.keyframes) | esm_js.hash_literals(new_steamui)
    modules, totals = {}, {"translated": 0, "kept": 0, "ties": 0, "dropped": 0}
    for chain, module in parent.modules.items():
        classes, counts = translate_classes(module.classes, table, present)
        for k, v in counts.items():
            totals[k] += v
        if classes:
            modules[chain] = Module(module.id, classes)
    lost = [c for c in parent.modules if c not in modules]
    stages = dict(result.stages)
    changed = sum(1 for c, m in modules.items() for k, v in m.classes.items() if parent.modules[c].classes.get(k) != v)
    counts = {
        "modules": len(modules), "lost chains": len(lost),
        "values changed from the parent": changed,
        "renamed classes": len(renamed),
        "renamed classes matched": sum(1 for o in renamed if o in table["map"] or o in table["multi"]),
        "matched by position only": stages.get("neighbour (rule order, position only)", 0),
        "ties": len(table["multi"]),
        **{f"values {k}": v for k, v in totals.items()},
    }
    return Carried(modules, [], lost, counts, table)
