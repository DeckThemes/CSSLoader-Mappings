"""Check generated mappings against a Steam build: do the classes a client ends up with exist in its CSS?

Resolves either output format the way CSS Loader does:
  mappings.json: per key, the value for the closest version at or below the client's,
      on the client's branch, like css_mappings.py in CSS Loader 2.2
  beta.json / stable.json: the last entry of every list, like css_inject.py in CSS Loader 2.1.x
Many keys are classes with no CSS rules of their own, so expect well under 100% even when everything is right:
compare branches, or before and after a change.
"""
from . import steam
from .esm import css


def closest(versions: dict, target: str, same_branch: set[str]):
    """Mirror of Mappings.get_closest_from_steam_version_dict in CSS Loader's css_mappings.py."""
    if target in versions:
        return target, versions[target]
    for key, value in sorted(versions.items(), key=lambda x: int(x[0]), reverse=True):
        if key in same_branch and int(key) < int(target):
            return key, value
    return None


def resolve(mappings: dict, version: str, branch: str) -> dict[str, str]:
    """theme name ({module}_{key}) -> class, for a client of this version and branch."""
    same_branch = {v for v, b in mappings["versions"].items() if branch in b}
    found = closest(mappings["versions"], version, same_branch)
    if not found:
        raise SystemExit(f"no {branch} version at or below {version} in the mappings")
    target = found[0]
    resolved = {}
    for chain_id, module in mappings["module_mappings"].items():
        name = module["name"] or f"_{chain_id}"
        for key, per_version in module["classname_mappings"].items():
            hit = closest(per_version, target, same_branch)
            resolved[f"{name}_{key}"] = hit[1] if hit else list(per_version.values())[-1]
    return resolved


def resolve_legacy(lists: dict[str, list[str]]) -> dict[str, str]:
    return {key: entries[-1] for key, entries in lists.items() if entries}


def check(resolved: dict[str, str], steamui: str) -> dict:
    files = css.module_css_files(steamui) if steam.is_module_build(steamui) else css.webpack_css_files(steamui)
    defined = css.StyleIndex.from_files(files)
    known = defined.classes() | set(defined.keyframes)
    classy = {name: value for name, value in resolved.items() if value and not value[0].isdigit()}
    missing = [(n, v) for n, v in classy.items() if not all(part in known for part in v.split(" "))]
    return {"names": len(classy), "present": len(classy) - len(missing), "missing": missing}
