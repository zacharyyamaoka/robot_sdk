"""Assemble `site/data/graph.json` (schema `robot-sdk-graph/1`, docs/graph-schema.md) from the sibling checkouts."""

from __future__ import annotations

import ast
import dataclasses
import datetime
import json
import pathlib
import re
import subprocess
import tomllib

from . import conformance
from . import declaration as decl
from . import languages
from . import places
from .scan import SHARED_TYPES, PackageScan, TypeIndex

SDK = pathlib.Path(__file__).resolve().parents[2]  # this robot_sdk checkout
ROOT = SDK.parent  # sibling checkouts live next to it: /home/bam/<repo>
OUT = SDK / "site" / "data" / "graph.json"
SCHEMA = "robot-sdk-graph/1"
GITHUB = "https://github.com/zacharyyamaoka"
# The inputs a scan reads; a dirty file elsewhere in a checkout (a lockfile, a report) doesn't change the graph.
# cpp/ … tests/*parity*: what `languages` reads (2026-11-25; a git pathspec's * crosses folders).
SCANNED = ("src", "pyproject.toml", decl.FILE, "status.json", "README.md",
           "cpp", "python", "rust", "Cargo.toml", "tests/*parity*")  # fmt: skip


def normalize(requirement: str) -> str:
    name = re.split(r"[\s<>=~!\[;@(]", requirement.strip(), maxsplit=1)[0]
    return name.lower().replace("-", "_").replace(".", "_")


def pyproject(repo: pathlib.Path) -> dict:
    return tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))


# bam_ws keeps each repo at src/<category>/<name> (its own ws.toml says which; ~/bam_ws/tools/workspace/ws.py).
CATEGORIES = ("core", "dev", "deployments", "external")


def checkouts(root: pathlib.Path) -> dict[str, pathlib.Path]:
    """Every sibling checkout by folder name: `root`'s own children first (links included: robot_sdk's uv sources name
    them, e.g. ../cad2robot), then, when `root` is a bam_ws category folder, the real folders of the other categories.
    WHY the other categories (2026-11-30): bam_ws split the flat folder into core/ dev/ …, and agents and dev packages
    declare themselves from dev/; a link there (dev/robot_msgs -> ../core/robot_msgs, ws.py's compat links) is the same
    checkout again and is skipped. A flat clone (CI) has no categories, so it reads `root` alone, as before."""
    found = {p.name: p for p in sorted(root.iterdir()) if p.is_dir()} if root.is_dir() else {}
    if root.name in CATEGORIES:
        seen = {p.resolve() for p in found.values()}
        for category in CATEGORIES:
            folder = root.parent / category
            if category == root.name or not folder.is_dir():
                continue
            for p in sorted(folder.iterdir()):
                if p.is_dir() and not p.is_symlink() and p.name not in found and p.resolve() not in seen:
                    found[p.name] = p
                    seen.add(p.resolve())
    return found


def category_of(repo: pathlib.Path) -> str:
    """The package's own word (`category` in its ws.toml), else the bam_ws folder it sits in, else dev (ws.py's rule)."""
    try:
        said = tomllib.loads((repo / "ws.toml").read_text(encoding="utf-8")).get("category")
    except (OSError, tomllib.TOMLDecodeError):
        said = None
    if said in CATEGORIES:
        return said
    parent = repo.resolve().parent.name
    return parent if parent in CATEGORIES else "dev"


def sdk_packages(root: pathlib.Path, sdk: pathlib.Path) -> list[str]:
    """Import names (== repo names) of robot_sdk's pins, in pin order (viewers are pinned like any package)."""
    by_pypi = {}
    for repo in [p for p in checkouts(root).values() if (p / "pyproject.toml").exists()]:
        try:
            by_pypi[normalize(pyproject(repo)["project"]["name"])] = repo.name
        except (KeyError, tomllib.TOMLDecodeError):
            continue
    # WHY the uv source's folder wins (2026-11-30, the first CI run with declared members): two checkouts with one PyPI
    # name (traj_compare and its renamed GitHub repo trajectory_comparison_viewer, both cloned) must resolve to the
    # folder robot_sdk's own [tool.uv.sources] names, never to whichever sorted last.
    sources = pyproject(sdk).get("tool", {}).get("uv", {}).get("sources", {})
    found = checkouts(root)
    for name, source in sources.items():
        folder = pathlib.Path(source["path"]).name if isinstance(source, dict) and "path" in source else None
        if folder in found and (found[folder] / "pyproject.toml").exists():
            by_pypi[normalize(name)] = folder
    ids = [by_pypi[normalize(d)] for d in pyproject(sdk)["project"]["dependencies"] if normalize(d) in by_pypi]
    return list(dict.fromkeys(ids))


def declared_role(repo: pathlib.Path) -> str | None:
    try:
        return tomllib.loads((repo / decl.FILE).read_text(encoding="utf-8")).get("role")
    except (OSError, tomllib.TOMLDecodeError):
        return None


def agent_repos(root: pathlib.Path) -> list[str]:
    """Sibling checkouts whose own robot-sdk.toml says role = "agent". WHY discovered, not listed: an agent joins the
    directory by declaring itself in its repo; robot_sdk keeps no list of agents (Zach, 2026-11-24: "its decentralized")."""
    return sorted(name for name, repo in checkouts(root).items() if declared_role(repo) == "agent")


def declared_packages(root: pathlib.Path, pinned: list[str]) -> list[str]:
    """Sibling checkouts that declare themselves a package (role library or viewer) but robot_sdk does not pin: the
    directory's unpinned members, usually dev packages. WHY (Zach, 2026-11-30: "we have way more packages now that are
    not in robot SDK. please add them"; "a filter between core and dev packages"): a package joins the directory by its
    own robot-sdk.toml, like an agent; a pin only says it is in the installable set. A second checkout of a pinned
    package (another branch's folder, an alias link) has the same PyPI name or folder and is not a second member."""
    found = checkouts(root)
    taken_pypi, taken_dirs = set(), set()
    for pkg in pinned:
        if pkg in found and (found[pkg] / "pyproject.toml").is_file():
            taken_dirs.add(found[pkg].resolve())
            try:
                taken_pypi.add(normalize(pyproject(found[pkg])["project"]["name"]))
            except (KeyError, tomllib.TOMLDecodeError):
                pass
    out = []
    for name, repo in found.items():
        if name in pinned or declared_role(repo) not in ("library", "viewer") or not (repo / "pyproject.toml").is_file():
            continue
        try:
            pypi = normalize(pyproject(repo)["project"]["name"])
        except (KeyError, tomllib.TOMLDecodeError):
            continue
        if pypi in taken_pypi or repo.resolve() in taken_dirs:
            continue
        taken_pypi.add(pypi)
        taken_dirs.add(repo.resolve())
        out.append(name)
    return sorted(out)


def link_problems(declared: decl.Declaration, meta: dict, folder: str) -> list[str]:
    """The links the code can check: github is this repo's, pypi names this pyproject's project."""
    problems = []
    text = declared.path.read_text(encoding="utf-8")
    line = lambda key: next((n for n, l in enumerate(text.splitlines(), 1) if re.match(rf"\s*{key}\s*=", l)), 1)  # noqa: E731
    want = {"github": repo_url(meta, folder)}
    if "pypi" in declared.links or declared.role != "agent":
        want["pypi"] = f"https://pypi.org/project/{meta['project']['name']}/"
    for key, url in want.items():
        got = declared.links.get(key)
        if got is not None and got.rstrip("/") != url.rstrip("/"):
            problems.append(f"{decl.FILE}:{line(key)}: links.{key} is {got!r}, but pyproject.toml makes it {url!r}")
    return problems


def git_source(repo: pathlib.Path) -> str:
    def run(*args: str) -> str:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False).stdout

    sha = run("rev-parse", "--short=7", "HEAD").strip() or "unknown"
    dirty = run("status", "--porcelain", "--", *SCANNED).strip()
    return f"{sha}-dirty" if dirty else sha


def deps_of(meta: dict, pypi_to_id: dict[str, str]) -> dict:
    project = meta["project"]
    pick = lambda reqs: list(dict.fromkeys(pypi_to_id[n] for n in map(normalize, reqs) if n in pypi_to_id))  # noqa: E731
    extras = {k: pick(v) for k, v in project.get("optional-dependencies", {}).items()}
    return {"required": pick(project.get("dependencies", [])), "extras": extras}


def repo_url(meta: dict, package: str) -> str:
    urls = {k.lower(): v for k, v in meta["project"].get("urls", {}).items()}
    url = urls.get("repository") or urls.get("source") or f"{GITHUB}/{package}"
    return url.removesuffix(".git").rstrip("/")


def sdk_layers(sdk: pathlib.Path) -> dict[str, str]:
    """robot_sdk's own LAYERS table (src/robot_sdk/__init__.py), read without importing it."""
    tree = ast.parse((sdk / "src" / "robot_sdk" / "__init__.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "LAYERS" for t in node.targets):
            return ast.literal_eval(node.value)
    return {}


@dataclasses.dataclass
class Built:
    graph: dict
    lints: dict[str, decl.Lint]


def build(root: pathlib.Path = ROOT, sdk: pathlib.Path = SDK, overrides: dict[str, pathlib.Path] | None = None,
          ids: list[str] | None = None, online: bool = False) -> Built:
    """`overrides` maps a package id to a different checkout (the lint's mutation tests point one at a temp copy).
    `ids` names the package folders to scan instead of robot_sdk's pins (versions.py's Latest release: the tagged trees,
    whose pyproject may carry an older PyPI name than the pin, e.g. robot_models v0.2.0 = robot-model-ladders)."""
    overrides = overrides or {}
    found = checkouts(root)
    repo_of = lambda pkg: overrides.get(pkg, found.get(pkg, root / pkg))  # noqa: E731
    live = ids is None  # the live directory; a release graph (versions.py) names its tagged trees and lints no repo
    pinned = sdk_packages(root, sdk) if live else list(ids)
    ids = pinned + (declared_packages(root, pinned) if live else [])
    metas = {pkg: pyproject(repo_of(pkg)) for pkg in ids}
    pypi_to_id = {normalize(m["project"]["name"]): pkg for pkg, m in metas.items()}
    index = TypeIndex(root)
    layers = sdk_layers(sdk)

    packages, uses, lints, sources, boxes = [], [], {}, {}, []
    for pkg in ids:
        repo, meta = repo_of(pkg), metas[pkg]
        sources[pkg] = git_source(repo)
        declared = decl.Declaration.read(repo)
        # the import name: a repo named with dashes (gripper-collision-tuner) imports with underscores
        rows = [] if pkg in SHARED_TYPES else PackageScan(repo, pkg.replace("-", "_"), index).rows()
        result = decl.lint(pkg, rows, declared)
        if declared:
            result.failures += link_problems(declared, meta, pkg)
            if declared.role == "agent":
                result.failures.append(f"{decl.FILE}: role 'agent' on a pinned package; an agent is not a package")
            result.status = "fail" if result.failures else result.status
        # WHY no "disagrees with robot_sdk's LAYERS" failure any more (Zach, 2026-11-30: "each package ... should have
        # the information itself. so it can tell you what layer it lives in"): the package's own `layer` is the fact;
        # src/robot_sdk/__init__.py's LAYERS is generated from it (readme.py). The dependency rule is what holds a
        # layer true (tools/check_layers.py): a package cannot claim a layer its own imports contradict.
        if declared and declared.boxes:
            rows_of_boxes, failures = places.lint(pkg, declared.boxes, places.PublicNames(repo, pkg.replace("-", "_")),
                                                  decl.FILE)  # fmt: skip
            boxes += rows_of_boxes
            result.failures += failures
            result.status = "fail" if result.failures else result.status
        lints[pkg] = result
        role = (declared and declared.role) or "library"
        packages.append({
            "id": pkg,
            "pypi": meta["project"]["name"],
            "repo_url": repo_url(meta, pkg),
            "role": role,
            "layer": (declared and declared.layer) or layers.get(pkg) or ("viewers" if role == "viewer" else "leaf"),
            "one_line": (declared and declared.one_line) or meta["project"].get("description", ""),
            "summary": declared.summary if declared else None,
            "use_when": declared.use_when if declared else None,
            "links": dict(declared.links) if declared else {"github": repo_url(meta, pkg)},
            "version": meta["project"].get("version"),
            "deps": deps_of(meta, pypi_to_id),
            "declaration": decl.FILE if declared else None,
            "lint": result.status,
            "languages": languages.detect(repo, pkg),
            # 2026-11-30 (Zach: "a filter between core and dev packages"): where the package says it lives, and
            # whether robot-sdk pins it (in the installable set) or it joined by its own declaration only.
            "category": category_of(repo),
            "pinned": pkg in pinned,
        })  # fmt: skip
        for use in rows:
            uses.append({
                "package": pkg, "type": use.type, "kind": use.kind, "symbol": use.symbol, "where": use.where,
                "public": use.public, "declared": (use.type, use.kind, use.symbol) in result.declared, "verified": True,
            })  # fmt: skip
        for use in result.missing:
            uses.append({
                "package": pkg, "type": use.type, "kind": use.kind, "symbol": use.symbol, "where": use.where,
                "public": True, "declared": True, "verified": False,
            })  # fmt: skip

    agents = []
    for folder in agent_repos(root):
        repo = repo_of(folder)
        declared = decl.Declaration.read(repo)
        # WHY optional (2026-11-25): an agent that imports no package at runtime ships no pyproject.toml
        # (robot_sdk_cpp_agent reads source at pinned commits); it builds on nothing, and the build must not crash on it.
        meta = pyproject(repo) if (repo / "pyproject.toml").is_file() else {"project": {"name": folder}}
        sources[folder] = git_source(repo)
        deps = deps_of(meta, pypi_to_id)
        builds_on = list(dict.fromkeys(deps["required"] + [d for ex in deps["extras"].values() for d in ex]))
        failures = list(declared.problems) + link_problems(declared, meta, folder)
        stated = declared.agent.get("builds_on") or []
        if sorted(stated) != sorted(builds_on):
            failures.append(f"{decl.FILE}: builds_on {sorted(stated)} but pyproject.toml's dependencies import "
                            f"{sorted(builds_on)}")  # fmt: skip
        if declared.entries:
            failures.append(f"{decl.FILE}: an agent declares no [[consumes]]/[[produces]]; those are a package's API")
        if declared.boxes:  # code that lives only inside an agent box is the box's own fact (2026-11-30)
            rows_of_boxes, box_failures = places.lint(folder, declared.boxes,
                                                      places.PublicNames(repo, places.import_packages(repo)), decl.FILE)
            boxes += rows_of_boxes
            failures += box_failures
        lints[folder] = decl.Lint("fail" if failures else "pass", failures, set(), [])
        status_name = declared.agent.get("status") or "status.json"
        status_file = repo / status_name
        if declared.agent.get("status") and not status_file.exists():
            lints[folder].failures.append(f"{decl.FILE}: status = {status_name!r}, but the repo has no such file")
            lints[folder].status = "fail"
        agents.append({
            "id": folder,
            "name": declared.agent.get("name") or folder,
            "repo_url": declared.links.get("github") or repo_url(meta, folder),
            "objective": declared.agent.get("objective") or "",
            "builds_on": builds_on,
            "status": json.loads(status_file.read_text(encoding="utf-8")) if status_file.exists() else None,
            "one_line": declared.one_line,
            "summary": declared.summary,
            "links": dict(declared.links),
            "declaration": decl.FILE,
            "lint": lints[folder].status,
            "category": category_of(repo),
        })  # fmt: skip

    for member, failures in places.implements_failures(boxes, decl.FILE).items():
        lints[member].failures += failures
        lints[member].status = "fail"
        for row in (*packages, *agents):
            if row["id"] == member:
                row["lint"] = "fail"
    order = {pkg: i for i, pkg in enumerate(ids)}
    kind_order = {"consumes": 0, "produces": 1, "imports": 2}
    uses.sort(key=lambda u: (order[u["package"]], u["type"], kind_order[u["kind"]], u["symbol"]))
    used = {u["type"] for u in uses}
    types = [
        {"id": t.id, "name": t.name, "package": t.package, "module": t.module, "what": t.what, "docs_url": t.docs_url}
        for t in sorted(index.types.values(), key=lambda t: t.id)
        if t.id in used
    ]
    unknown = sorted(used - {t["id"] for t in types})  # declared ids that name no shared type
    for type_id in unknown:
        for pkg, result in lints.items():
            if any(m.type == type_id for m in result.missing):
                result.failures.append(f"{decl.FILE}: {type_id} is not a shared type (no public class at that path)")
                result.status = "fail"
    types += [{"id": t, "name": t.rsplit(".", 1)[-1], "package": t.split(".")[0], "module": t.rsplit(".", 1)[0],
               "what": "", "docs_url": None} for t in unknown]  # fmt: skip
    sources = {"robot_sdk": git_source(sdk), **sources}
    # The conformance linter (2026-11-30, tools/sdk_graph/conformance.py): every member's repo against robot-sdk's
    # rules. Only for the live directory: a release graph is read from `git archive` trees, which have no remote.
    if live:
        conformance.annotate(packages, agents, repo_of, online)  # online: version-tagged also asks origin
    graph = {
        "schema": SCHEMA,
        "generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "sources": sources,
        "packages": packages,
        "types": types,
        "uses": uses,
        "agents": agents,
        # Where each black box sits in a robot (2026-11-30): `places` is this repo's hierarchy (places.py), `boxes` is
        # every [[boxes]] entry of every package's own robot-sdk.toml, in place order then package order.
        "places": places.as_rows(),
        # (a stable sort: inside one place a package's boxes keep the order its own robot-sdk.toml lists them in)
        "boxes": sorted(boxes, key=lambda b: (list(places.BY_ID).index(b["place"]) if b["place"] in places.BY_ID else 99,
                                              order.get(b["package"], len(order)))),
        # planned boxes: named in the outline, written by nobody. The hub's own (places.SLOTS), never a member's fact.
        "slots": places.slot_rows(),
        # the linter's rules (the docs' Linter page): robot_sdk's own, like the places
        "lint_rules": conformance.rule_rows(),
    }
    return Built(graph, lints)


def write(built: Built, out: pathlib.Path = OUT) -> None:
    out.write_text(json.dumps(built.graph, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
