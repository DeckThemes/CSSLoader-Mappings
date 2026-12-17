"""python3 -m mappings <command>

  update    add the Steam builds Valve currently ships that aren't in builds/ yet (or one local steamui folder)
  emit      write mappings.json, beta.json and stable.json (to out/)
  verify    check what CSS Loader would resolve for a build against that build's CSS
  explain   show the history of a theme name (gamepaddialog_Field, _T8kX7Odg_Field) or of a class
  cache     use a steamui folder copied from a client as a build's files (for builds Valve no longer lists)
"""
from __future__ import annotations
import argparse
import json
import os
import sys

from . import carry, emit, steam, verify, webpack
from .builds import BRANCHES, Build, Repo, parent_of


def _log(message: str):
    print(message, file=sys.stderr)


# ---------- update ----------

def _steamui_for(repo: Repo, build: Build, override: str | None) -> str:
    if override:
        return override
    cached = steam.cached_steamui(repo.cache_dir, build.branch, build.version)
    if cached:
        return cached
    if build.package:
        return steam.fetch(repo.cache_dir, build.branch, build.version, build.package, log=_log)
    raise SystemExit(f"no steamui for {build.key}: Valve's package isn't recorded for it. Copy the folder from a "
                     f"client on that version and run: python3 -m mappings cache add {build.key} <steamui folder>")


def _add_same_build(repo: Repo, twin: Build, branch: str, steamui: str | None, package: dict | None) -> list[str]:
    """Valve ships one client version on both branches while the beta is the stable release. The second branch
    gets the first one's build as it is: matching it again from another parent could give the same Steam build
    two different answers."""
    if package and twin.package and package["sha256"] != twin.package["sha256"]:
        raise SystemExit(f"{branch}/{twin.version} has the version of {twin.key} but a different package")
    clstamp = steam.clstamp(steamui) if steamui else None
    if clstamp and twin.clstamp and clstamp != twin.clstamp:
        raise SystemExit(f"{branch}/{twin.version} has the version of {twin.key} but CLSTAMP {clstamp}, not {twin.clstamp}")
    build = Build(twin.version, branch, twin.modules, twin.kind, twin.clstamp, twin.key, package or twin.package,
                  f"same build as {twin.key}")
    repo.save_build(build)
    return [f"### {build.key} ({build.kind} build" + (f", CLSTAMP {build.clstamp})" if build.clstamp else ")"),
            f"- Same Steam version as {twin.key}: its build was copied, nothing was matched again"]


def add_build(repo: Repo, branch: str, version: str, steamui: str | None, package: dict | None,
              parent_steamui: str | None = None, new_dump: dict | None = None) -> list[str]:
    """Carry the chains into a new build, save it, and return report lines (Markdown). Without a steamui folder,
    the build's package is downloaded."""
    builds = repo.load_builds()
    if any(b.branch == branch and b.version == version for b in builds):
        return [f"{branch}/{version} is already in builds/"]
    twin = next((b for b in builds if b.version == version), None)
    if twin:
        return _add_same_build(repo, twin, branch, steamui, package)
    steamui = steamui or steam.fetch(repo.cache_dir, branch, version, package, log=_log)
    chains = repo.load_chains()
    clstamp = steam.clstamp(steamui)
    kind = "module" if steam.is_module_build(steamui) else "webpack"
    parent = parent_of(builds, branch, version, kind)
    other = [b for b in builds if b.branch != branch and int(b.version) < int(version)]
    other_head = other[-1] if other else None

    if kind == "webpack":
        carried = carry.carry_webpack(parent, other_head, webpack.class_modules(steamui), version, branch,
                                      [c["chain"] for c in chains])
        source = "class-name modules read from the build's JS"
    else:
        if parent is None:
            raise SystemExit("a module build needs a parent build to be matched against")
        carried = carry.carry_module(parent, _steamui_for(repo, parent, parent_steamui), steamui, new_dump)
        table_path = os.path.join(repo.tables_dir, f"{clstamp or version}.json")
        os.makedirs(repo.tables_dir, exist_ok=True)
        with open(table_path, "w", encoding="utf-8") as fp:
            json.dump(carried.table, fp, indent=1)
        source = f"carried from {parent.key} by matching CSS ({os.path.relpath(table_path, repo.root)})"

    build = Build(version, branch, carried.modules, kind, clstamp, parent.key if parent else None, package, source)
    repo.save_build(build)
    if carried.new_chains:
        repo.save_chains(chains + carried.new_chains)

    lines = [f"### {build.key} ({kind} build" + (f", CLSTAMP {clstamp})" if clstamp else ")"),
             f"- Carried from: {build.parent or 'nothing (first build)'}",
             f"- Source: {source}" + (f", Valve package `{package['file']}`" if package else "")]
    lines += [f"- {name}: {value}" for name, value in carried.counts.items()]
    if carried.lost:
        lines.append(f"- Parent chains not found in this build: {', '.join(carried.lost[:20])}"
                     + (" ..." if len(carried.lost) > 20 else ""))
    checks = (carried.table or {}).get("checks", {})
    if "new_dump" in checks:
        c = checks["new_dump"]
        lines.append(f"- Check against a dump of the new build: {c['covered']}/{c['proven']} proven pairs matched, {c['wrong']} wrong")
    return lines


def cmd_update(args, repo: Repo) -> int:
    new_dump = None
    if args.new_dump:
        with open(args.new_dump, encoding="utf-8") as fp:
            new_dump = json.load(fp)
    if args.steamui:
        if not args.version or not args.branch or len(args.branch) != 1:
            raise SystemExit("--steamui needs --version and one --branch")
        steam.add_local(repo.cache_dir, args.branch[0], args.version, args.steamui)
        jobs = [(args.branch[0], args.version, args.steamui, None)]
    else:
        jobs = []
        for branch in args.branch or BRANCHES:
            release = steam.latest(branch)
            if os.path.exists(repo.build_path(branch, release.version)):
                _log(f"{branch}: {release.version} is already in builds/")
                continue
            jobs.append((branch, release.version, None, release.package))   # downloaded by add_build, if needed

    report = []
    for branch, version, path, package in jobs:
        _log(f"adding {branch}/{version}")
        report += add_build(repo, branch, version, path, package, args.parent_steamui, new_dump) + [""]
    text = "\n".join(report).strip() or "Everything is up to date."
    print(text)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fp:
            fp.write(text + "\n")
    return 0


# ---------- emit / verify / explain / cache ----------

def build_outputs(repo: Repo) -> tuple[dict, dict[str, list[str]]]:
    """(the mappings.json data, version -> the branches that shipped it)."""
    builds = repo.load_builds()
    data = emit.classname_mappings(builds, repo.load_chains(), repo.load_json(repo.ignore_path, []),
                                   repo.load_json(repo.legacy_path, {}), log=lambda *_: None)
    return data, emit.version_branches(builds)


def cmd_emit(args, repo: Repo) -> int:
    out = args.out or os.path.join(repo.root, "out")
    os.makedirs(out, exist_ok=True)
    data, branches = build_outputs(repo)
    written = [os.path.join(out, "mappings.json")]
    emit.write_json(written[0], data)
    for branch, version in emit.latest_versions(branches).items():
        written.append(os.path.join(out, f"{branch}.json"))
        emit.write_json(written[-1], emit.legacy_lists(data, version, branch, branches))
    _log("wrote " + ", ".join(os.path.relpath(p) for p in written))
    return 0


def cmd_verify(args, repo: Repo) -> int:
    branch, version = args.build.split("/")
    build = next((b for b in repo.load_builds() if b.branch == branch and b.version == version), None)
    if build is None:
        raise SystemExit(f"{args.build} is not in builds/")
    steamui = _steamui_for(repo, build, args.steamui)
    data, branches = build_outputs(repo)
    legacy = emit.legacy_lists(data, int(version), branch, branches)
    for label, resolved in (("mappings.json", verify.resolve(data, version, branch)),
                            (f"{branch}.json", verify.resolve_legacy(legacy))):
        result = verify.check(resolved, steamui)
        print(f"{label}: {result['present']}/{result['names']} names resolve to a class in {args.build}'s CSS "
              f"({result['present'] / max(result['names'], 1):.1%})")
        for name, value in result["missing"][: args.show_missing]:
            print(f"  missing: {name} -> {value}")
    return 0


def cmd_explain(args, repo: Repo) -> int:
    """Search the generated mappings, so names from the old translations (gamepaddialog_Field_...) are found too."""
    data, branches = build_outputs(repo)
    query = args.query.lstrip(".")
    hits = 0
    for chain_id, module in data["module_mappings"].items():
        name = module["name"] or f"_{chain_id}"
        for key, history in module["classname_mappings"].items():
            aliases = {f"_{chain_id}_{key}", f"{name}_{key}"}
            if query not in aliases and query not in history.values():
                continue
            hits += 1
            print(f"{name}_{key}  (chain {chain_id}, key {key})")
            for version, value in sorted(history.items(), key=lambda x: int(x[0])):
                branch = " + ".join(branches.get(version, ["older translations"]))
                print(f"  {branch:<18} {version:<11} {value}")
    if not hits:
        print(f"nothing in the mappings knows {args.query}")
        return 1
    return 0


def cmd_cache(args, repo: Repo) -> int:
    branch, version = args.build.split("/")
    print(steam.add_local(repo.cache_dir, branch, version, args.steamui))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m mappings", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("update", help="add new Steam builds to builds/")
    p.add_argument("--branch", action="append", choices=BRANCHES, help="only this branch (repeatable)")
    p.add_argument("--steamui", help="add this local steamui folder instead of downloading (needs --branch, --version)")
    p.add_argument("--version", help="client version of --steamui (\"Client version:\" in Steam's console_log.txt)")
    p.add_argument("--parent-steamui", help="the parent build's steamui folder, if it can't be downloaded")
    p.add_argument("--new-dump", help="a Save Mappings dump of the new build; only checks a module build's result")
    p.add_argument("--report", help="also write the report to this Markdown file")

    p = sub.add_parser("emit", help="write mappings.json, beta.json and stable.json")
    p.add_argument("--out", help="folder to write to (default: out/)")

    p = sub.add_parser("verify", help="check a build's resolved classes against its CSS")
    p.add_argument("build", help="<branch>/<version>, e.g. beta/1797035034")
    p.add_argument("--steamui", help="that build's steamui folder (default: cached or downloaded)")
    p.add_argument("--show-missing", type=int, default=0, metavar="N")

    p = sub.add_parser("explain", help="history of a theme name or a class")
    p.add_argument("query", help="gamepaddialog_Field, _T8kX7Odg_Field, or a class such as _3MI0qa8-3Jk-")

    p = sub.add_parser("cache", help="register a local steamui folder for a build")
    p.add_argument("action", choices=["add"])
    p.add_argument("build", help="<branch>/<version>")
    p.add_argument("steamui")

    args = parser.parse_args(argv)
    repo = Repo()
    return {"update": cmd_update, "emit": cmd_emit, "verify": cmd_verify, "explain": cmd_explain,
            "cache": cmd_cache}[args.command](args, repo)
