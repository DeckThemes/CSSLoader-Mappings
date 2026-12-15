"""Check a class table against independent evidence."""
from .matcher import HASHED_CLASS


def proven_pairs(new_dump: dict[str, dict[str, str]], old_dump: dict[str, dict[str, str]], min_overlap: float = 0.8) -> dict[str, str]:
    """old class -> new class pairs proven by a dump taken on the new build ("Save Mappings" on that client).

    That dump only reaches a few modules on a module build, but every pair in it is real: each of its modules is
    joined to the old module sharing the most readable keys, and a shared key gives one pair.
    """
    proven = {}
    old_modules = [m for m in old_dump.values() if isinstance(m, dict) and len(m) < 1000]
    for new_module in new_dump.values():
        best, best_score = None, 0.0
        for module in old_modules:
            score = len(new_module.keys() & module.keys()) / max(len(new_module), len(module), 1)
            if score > best_score:
                best, best_score = module, score
        if best is None or best_score < min_overlap:
            continue
        for key, value in new_module.items():
            if key in best and isinstance(value, str) and HASHED_CLASS.match(value):
                proven[best[key]] = value
    return proven


def check_proven(table_map: dict[str, str], proven: dict[str, str]) -> dict:
    covered = [o for o in proven if o in table_map]
    wrong = {o: (table_map[o], proven[o]) for o in covered if table_map[o] != proven[o]}
    return {"proven": len(proven), "covered": len(covered), "wrong": len(wrong), "wrong_examples": dict(list(wrong.items())[:10])}


def compare(table_map: dict[str, str], other: dict) -> dict:
    """Agreement with another old->new table in the same shape ("map" and "multi"), for example Millennium's."""
    other_map, other_multi = other.get("map", {}), other.get("multi", {})
    both = [o for o in table_map if o in other_map]
    disagree = {o: (table_map[o], other_map[o]) for o in both if table_map[o] != other_map[o]}
    return {
        "both": len(both),
        "disagree": len(disagree),
        "only_here": sum(1 for o in table_map if o not in other_map and o not in other_multi),
        "only_there": sum(1 for o in other_map if o not in table_map),
        "disagree_examples": dict(list(disagree.items())[:10]),
    }


def dump_coverage(table: dict, old_dump: dict[str, dict[str, str]], renamed: set[str]) -> dict:
    """How many keys of the old dump (the names themes use) point at a renamed class the table translates."""
    keys = translated = 0
    for module in old_dump.values():
        if not isinstance(module, dict) or len(module) >= 1000:
            continue
        for value in module.values():
            if isinstance(value, str) and value in renamed:
                keys += 1
                translated += value in table["map"] or value in table["multi"] or value in table["keyframes"]
    return {"class_keys": keys, "translated": translated}
