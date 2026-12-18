"""Pair every class of an old Steam build with its class in a new build.

"old" is the build a dump already exists for (today: stable, webpack), "new" is the build being added (today: the
module-build beta). Each stage only looks at classes no earlier stage matched:

  identity    readable class names that exist in both builds (DialogButton, gpfocus, ...)
  js          class-name objects that survived in the new build's JS, joined to the old dump by readable key
  unique      a signature (selector shapes + declarations) that belongs to exactly one class on each side,
              first comparing declaration values, then only property names
  neighbour   the same CSS source compiles to the same rule order, so the unmatched classes between two matched
              classes in an old file line up with the unmatched classes between their matches in the new file
  overlap     a class whose rules were edited between the builds shares most of its rules, but not all, with its
              new class: pair the two when each is the other's clear best by shared rules
  js order    the new JS declares one constant per class it still uses, in the order of the old module's keys, so
              the unmatched keys between two matched keys line up with the unclaimed constants between their matches
  ties        classes still indistinguishable at the end map to every candidate (themes need :is(.a,.b))

unique and neighbour repeat until neither finds anything, because every round shrinks the pools. Only then are
overlap and js order tried, and last the remaining gaps are paired by position, the least certain evidence.
"""
from __future__ import annotations
import collections
import difflib
import re
from dataclasses import dataclass, field

from .css import StyleIndex

# A hashed class name: webpack's css-loader (21-23 characters, always with a digit, capital, _ or -) or the
# module build's (11-12 characters and a trailing -).
HASHED_CLASS = re.compile(r"^(?=.*[0-9A-Z_-])[\w-]{21,23}$|^[\w-]{11,12}-$")

# Joining a JS class-name object to a module of the old dump: it must share this many keys, this share of the
# larger key set, and beat the runner-up by this margin. Modules with generic keys (Title, Container) look alike.
JS_MIN_SHARED_KEYS = 3
JS_MIN_OVERLAP = 0.8
JS_MIN_MARGIN = 0.1

# Pairing two classes by the rules they share: the pair must share this many rules and this share of the larger
# class's rules, and the runner-up on either side must stay this far behind.
OVERLAP_MIN_SHARED = 3
OVERLAP_MIN_SHARE = 0.5
OVERLAP_MIN_MARGIN = 0.25

# More candidates than this is not a tie worth keeping; the class stays unmatched.
MAX_TIE_CANDIDATES = 4
MAX_ROUNDS = 10


@dataclass
class MatchResult:
    map: dict[str, str] = field(default_factory=dict)            # old class -> new class
    multi: dict[str, list[str]] = field(default_factory=dict)    # old class -> equally likely new classes
    keyframes: dict[str, str] = field(default_factory=dict)      # old @keyframes name -> new name
    source: dict[str, str] = field(default_factory=dict)         # old class -> stage that matched it
    stages: list[tuple[str, int]] = field(default_factory=list)  # (stage, matches) for the printed summary
    js_conflicts: int = 0


class _Pools:
    """Which classes are still unmatched on each side."""

    def __init__(self, result: MatchResult):
        self.result = result
        self.taken_new: set[str] = set()

    def free_old(self, name: str) -> bool:
        return name not in self.result.map

    def free_new(self, name: str) -> bool:
        return name not in self.taken_new

    def take(self, found: dict[str, str], stage: str):
        self.result.map.update(found)
        self.taken_new.update(found.values())
        for old in found:
            self.result.source[old] = stage


def _signature(counter: collections.Counter) -> frozenset:
    return frozenset(counter.items())


def _shapes(counter: collections.Counter) -> frozenset:
    """The (media context, selector shape) pairs of a class, ignoring its declarations."""
    return frozenset(key[:2] for key in counter)


def _unique_pairs(old_groups: dict, new_groups: dict) -> dict[str, str]:
    """Pair signatures that have exactly one member on each side."""
    return {members[0]: new_groups[sig][0] for sig, members in old_groups.items()
            if len(members) == 1 and len(new_groups.get(sig, ())) == 1}


def _drop_shared_targets(found: dict[str, str]) -> dict[str, str]:
    """A new class claimed by two old classes is ambiguous: drop both claims."""
    claims = collections.Counter(found.values())
    return {old: new for old, new in found.items() if claims[new] == 1}


# ---------- stages ----------

def match_identity(old: StyleIndex, new: StyleIndex) -> dict[str, str]:
    return {name: name for name in old.classes() & new.classes()}


def match_js(old: StyleIndex, js_maps: list[dict[str, str]], old_dump: dict[str, dict[str, str]], pools: _Pools):
    """Anchor on class-name objects still present in the new build's JS. Returns (found, conflicts)."""
    found: dict[str, str] = {}
    conflicts = 0
    modules = [m for m in old_dump.values() if isinstance(m, dict) and len(m) < 1000]
    for new_map in js_maps:
        keys = set(new_map)
        scored = sorted(
            ((len(keys & m.keys()) / max(len(keys), len(m)), i) for i, m in enumerate(modules)
             if len(keys & m.keys()) >= JS_MIN_SHARED_KEYS),
            reverse=True,
        )
        if not scored or scored[0][0] < JS_MIN_OVERLAP or (len(scored) > 1 and scored[1][0] >= scored[0][0] - JS_MIN_MARGIN):
            continue
        module = modules[scored[0][1]]
        for key in keys & module.keys():
            old_class, new_class = module[key], new_map[key]
            # classes with no CSS rules count too: the JS is the only evidence for them
            if not isinstance(old_class, str) or not (old_class in old.strict or HASHED_CLASS.match(old_class)):
                continue
            if found.get(old_class, new_class) != new_class:
                conflicts += 1
                found.pop(old_class)
                continue
            found[old_class] = new_class
    found = {o: n for o, n in _drop_shared_targets(found).items() if pools.free_old(o) and pools.free_new(n)}
    return found, conflicts


def match_unique(old: StyleIndex, new: StyleIndex, level: str, pools: _Pools) -> dict[str, str]:
    """level is "strict" (declaration values) or "loose" (property names only)."""
    old_groups, new_groups = collections.defaultdict(list), collections.defaultdict(list)
    for name, counter in getattr(old, level).items():
        if pools.free_old(name):
            old_groups[_signature(counter)].append(name)
    for name, counter in getattr(new, level).items():
        if pools.free_new(name):
            new_groups[_signature(counter)].append(name)
    return _unique_pairs(old_groups, new_groups)


def _align_gap(old: StyleIndex, new: StyleIndex, gap_old: list[str], gap_new: list[str]) -> tuple[dict, dict]:
    """Pair the classes between two anchors. Returns (paired by signature, paired by position only).

    A signature that is unique inside the gap wins first. The rest is aligned in order like a diff, on property
    names. Whatever is still left had its declarations edited: with equal counts on both sides, it is paired in
    order where the selector shapes agree.
    """
    found: dict[str, str] = {}
    for level in ("strict", "loose"):
        old_groups, new_groups = collections.defaultdict(list), collections.defaultdict(list)
        taken = set(found.values())
        for name in gap_old:
            if name not in found:
                old_groups[_signature(getattr(old, level)[name])].append(name)
        for name in gap_new:
            if name not in taken:
                new_groups[_signature(getattr(new, level)[name])].append(name)
        found.update(_unique_pairs(old_groups, new_groups))

    rest_old = [n for n in gap_old if n not in found]
    rest_new = [n for n in gap_new if n not in set(found.values())]
    diff = difflib.SequenceMatcher(None, [_signature(old.loose[n]) for n in rest_old],
                                   [_signature(new.loose[n]) for n in rest_new], autojunk=False)
    for block in diff.get_matching_blocks():
        for k in range(block.size):
            found[rest_old[block.a + k]] = rest_new[block.b + k]

    rest_old = [n for n in rest_old if n not in found]
    rest_new = [n for n in rest_new if n not in set(found.values())]
    positional = {}
    if rest_old and len(rest_old) == len(rest_new):
        positional = {o: n for o, n in zip(rest_old, rest_new) if _shapes(old.loose[o]) == _shapes(new.loose[n])}
    return found, positional


def match_neighbours(old: StyleIndex, new: StyleIndex, pools: _Pools, positional: bool) -> tuple[dict, dict]:
    """Returns (paired by a signature inside a gap, paired by position only)."""
    found: dict[str, str] = {}
    by_position: dict[str, str] = {}
    new_position = {name: (file, i) for file, names in new.order.items() for i, name in enumerate(names)}
    for names in old.order.values():
        anchors = [(i, name) for i, name in enumerate(names) if not pools.free_old(name)]
        for (i1, a1), (i2, a2) in zip(anchors, anchors[1:]):
            gap_old = [n for n in names[i1 + 1 : i2] if n not in found and n not in by_position]
            p1, p2 = new_position.get(pools.result.map[a1]), new_position.get(pools.result.map[a2])
            # both anchors must sit in the same new file, in the same order
            if not gap_old or not p1 or not p2 or p1[0] != p2[0] or p2[1] <= p1[1]:
                continue
            claimed = set(found.values()) | set(by_position.values())
            gap_new = [n for n in new.order[p1[0]][p1[1] + 1 : p2[1]] if pools.free_new(n) and n not in claimed]
            if gap_new:
                exact, loose = _align_gap(old, new, gap_old, gap_new)
                found.update(exact)
                if positional:
                    by_position.update(loose)
    claims = collections.Counter(list(found.values()) + list(by_position.values()))
    return ({o: n for o, n in found.items() if claims[n] == 1},
            {o: n for o, n in by_position.items() if claims[n] == 1})


def _best_overlaps(counters: dict, others: dict, index: dict) -> dict[str, tuple]:
    """For every class in counters: (best partner, its share, the runner-up's share), by rules shared."""
    best = {}
    for name, counter in counters.items():
        shared = collections.Counter()
        for signature, count in counter.items():
            for other in index.get(signature, ()):
                shared[other] += min(count, others[other][signature])
        total = sum(counter.values())
        ranked = sorted(((n / max(total, sum(others[o].values())), n, o) for o, n in shared.items()), reverse=True)
        if ranked and ranked[0][1] >= OVERLAP_MIN_SHARED:
            best[name] = (ranked[0][2], ranked[0][0], ranked[1][0] if len(ranked) > 1 else 0.0)
    return best


def match_overlap(old: StyleIndex, new: StyleIndex, level: str, pools: _Pools) -> dict[str, str]:
    """Pair classes that share most of their rules when each is the other's best partner by a clear margin.
    level is "strict" (declaration values) or "loose" (property names only)."""
    free_old = {n: c for n, c in getattr(old, level).items() if pools.free_old(n)}
    free_new = {n: c for n, c in getattr(new, level).items() if pools.free_new(n)}
    old_index, new_index = collections.defaultdict(list), collections.defaultdict(list)
    for name, counter in free_old.items():
        for signature in counter:
            old_index[signature].append(name)
    for name, counter in free_new.items():
        for signature in counter:
            new_index[signature].append(name)
    forward = _best_overlaps(free_old, free_new, new_index)
    backward = _best_overlaps(free_new, free_old, old_index)
    found = {}
    for name, (partner, share, runner_up) in forward.items():
        back = backward.get(partner)
        if (share >= OVERLAP_MIN_SHARE and share - runner_up >= OVERLAP_MIN_MARGIN
                and back and back[0] == name and back[1] - back[2] >= OVERLAP_MIN_MARGIN):
            found[name] = partner
    return found


def _share(old_counter: collections.Counter | None, new_counter: collections.Counter | None) -> float:
    if not old_counter or not new_counter:
        return 0.0
    shared = sum(min(count, new_counter[signature]) for signature, count in old_counter.items())
    return shared / max(sum(old_counter.values()), sum(new_counter.values()))


def match_js_order(old: StyleIndex, new: StyleIndex, constants: dict[str, list[str]],
                   old_dump: dict[str, dict[str, str]], pools: _Pools) -> dict[str, str]:
    """Pair the unmatched keys of a module with the unclaimed class constants declared between its matched keys.

    Inside such a gap a key that clearly shares the most rules with a constant gets it (two modules can have the
    same CSS; only the declaration order tells their classes apart). What is left is paired in order when as many
    keys as constants remain: classes the JS no longer uses have no constant, so the counts often differ.
    """
    position = {}
    for file, names in constants.items():
        for i, name in enumerate(names):
            position.setdefault(name, (file, i))
    found: dict[str, str] = {}
    for module in old_dump.values():
        if not isinstance(module, dict):
            continue
        keys = [v for v in dict.fromkeys(module.values())
                if isinstance(v, str) and (v in old.strict or HASHED_CLASS.match(v))]
        anchors = [(i, position[pools.result.map[v]]) for i, v in enumerate(keys)
                   if v in pools.result.map and pools.result.map[v] in position]
        for (i1, p1), (i2, p2) in zip(anchors, anchors[1:]):
            if p1[0] != p2[0] or p2[1] <= p1[1]:
                continue
            claimed = set(found.values())
            gap_old = [v for v in keys[i1 + 1 : i2] if pools.free_old(v) and v not in found]
            gap_new = [n for n in constants[p1[0]][p1[1] + 1 : p2[1]] if pools.free_new(n) and n not in claimed]
            if not gap_old or not gap_new:
                continue
            for name in list(gap_new):
                ranked = sorted(((_share(old.loose.get(o), new.loose.get(name)), o) for o in gap_old), reverse=True)
                runner_up = ranked[1][0] if len(ranked) > 1 else 0.0
                if ranked[0][0] >= OVERLAP_MIN_SHARE and ranked[0][0] - runner_up >= OVERLAP_MIN_MARGIN:
                    found[ranked[0][1]] = name
                    gap_old.remove(ranked[0][1])
                    gap_new.remove(name)
            if gap_old and len(gap_old) == len(gap_new):
                found.update(zip(gap_old, gap_new))
    return _drop_shared_targets(found)


def match_ties(old: StyleIndex, new: StyleIndex, pools: _Pools) -> dict[str, list[str]]:
    new_groups = collections.defaultdict(list)
    for name, counter in new.strict.items():
        if pools.free_new(name):
            new_groups[_signature(counter)].append(name)
    ties = {}
    for name, counter in old.strict.items():
        candidates = new_groups.get(_signature(counter), [])
        if pools.free_old(name) and 1 < len(candidates) <= MAX_TIE_CANDIDATES:
            ties[name] = sorted(candidates)
    return ties


def match_keyframes(old: StyleIndex, new: StyleIndex, classes: dict[str, str]) -> dict[str, str]:
    """@keyframes names: the matching class first, then unique bodies, then file order between matched ones.

    CSS modules hash a class and a @keyframes of the same local name to the same name (.spin and @keyframes spin
    are both _1abc...), in both builds. So when the old name is also a matched class, the class's new name is the
    answer. Comparing bodies alone mixes up look-alike animations (coinFlipTop, coinFlipBottom, ...).
    """
    found = {name: name for name in old.keyframes.keys() & new.keyframes.keys()}
    for name in old.keyframes:
        if name not in found and classes.get(name) in new.keyframes:
            found[name] = classes[name]
    old_groups, new_groups = collections.defaultdict(list), collections.defaultdict(list)
    for name, sig in old.keyframes.items():
        if name not in found:
            old_groups[sig].append(name)
    for name, sig in new.keyframes.items():
        if name not in found.values():
            new_groups[sig].append(name)
    found.update(_unique_pairs(old_groups, new_groups))

    new_position = {n: (f, i) for f, names in new.keyframes_order.items() for i, n in enumerate(names)}
    for names in old.keyframes_order.values():
        anchors = [(i, n) for i, n in enumerate(names) if n in found]
        for (i1, a1), (i2, a2) in zip(anchors, anchors[1:]):
            gap_old = [n for n in names[i1 + 1 : i2] if n not in found]
            p1, p2 = new_position.get(found[a1]), new_position.get(found[a2])
            if not gap_old or not p1 or not p2 or p1[0] != p2[0]:
                continue
            gap_new = [n for n in new.keyframes_order[p1[0]][p1[1] + 1 : p2[1]] if n not in found.values()]
            if len(gap_new) == len(gap_old):
                found.update(zip(gap_old, gap_new))
    return {o: n for o, n in found.items() if o != n}


# ---------- all stages ----------

def match(old: StyleIndex, new: StyleIndex, js_maps: list[dict[str, str]] | None = None,
          old_dump: dict[str, dict[str, str]] | None = None,
          js_constants: dict[str, list[str]] | None = None) -> MatchResult:
    result = MatchResult()
    pools = _Pools(result)

    identity = match_identity(old, new)
    pools.take(identity, "identity")
    result.stages.append(("identity (same readable name in both builds)", len(identity)))

    if js_maps and old_dump:
        found, result.js_conflicts = match_js(old, js_maps, old_dump, pools)
        pools.take(found, "js")
        result.stages.append(("js (class-name objects still in the new build's JS)", len(found)))

    totals = collections.Counter()
    for _ in range(MAX_ROUNDS):
        progress = 0
        for level in ("strict", "loose"):
            found = match_unique(old, new, level, pools)
            pools.take(found, f"unique-{level}")
            totals[f"unique-{level}"] += len(found)
            progress += len(found)
        exact, _ = match_neighbours(old, new, pools, positional=False)
        pools.take(exact, "neighbour")
        totals["neighbour"] += len(exact)
        progress += len(exact)
        if not progress:
            for level in ("strict", "loose"):
                found = match_overlap(old, new, level, pools)
                pools.take(found, f"overlap-{level}")
                totals["overlap"] += len(found)
                progress += len(found)
        if not progress and js_constants and old_dump:
            found = match_js_order(old, new, js_constants, old_dump, pools)
            pools.take(found, "js-order")
            totals["js-order"] += len(found)
            progress += len(found)
        if not progress:
            _, by_position = match_neighbours(old, new, pools, positional=True)
            pools.take(by_position, "neighbour-position")
            totals["neighbour-position"] += len(by_position)
            if not by_position:
                break
    result.stages += [
        ("unique strict signature", totals["unique-strict"]),
        ("unique loose signature", totals["unique-loose"]),
        ("neighbour (rule order, same properties)", totals["neighbour"]),
        ("overlap (most rules shared)", totals["overlap"]),
        ("js order (constants declared in key order)", totals["js-order"]),
        ("neighbour (rule order, position only)", totals["neighbour-position"]),
    ]

    result.multi = match_ties(old, new, pools)
    result.stages.append(("ties (one-to-many)", len(result.multi)))
    result.keyframes = match_keyframes(old, new, result.map)
    result.stages.append(("keyframes", len(result.keyframes)))

    # Readable names that exist in both builds change nothing, so they stay out of the table. Hashed classes that
    # kept their name stay in: between two module builds that is most classes, and translating a dump must keep them.
    result.map = {o: n for o, n in result.map.items() if o != n or HASHED_CLASS.match(o)}
    result.source = {o: s for o, s in result.source.items() if o in result.map}
    return result
