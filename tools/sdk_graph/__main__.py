"""python -m tools.sdk_graph [build|check [--online]|readme|draft <package>|health|versions]

  build (default)  scan the sibling checkouts and write site/data/graph.json
  check            lint every robot-sdk.toml against the code; exit 1 naming file:line on any mismatch; then the
                   conformance linter over every member's repo (tools/sdk_graph/conformance.py: exit 1 on any `fail`
                   rule, warnings reported); then each package's landing page: [links] site declared + the README
                   links to it (reported, never exit 1)
    --online       also ask origin for each package's v<version> tag (version-tagged); fetch every declared link;
                   exit 1 on any that doesn't answer 200 (a PyPI 404 = unpublished),
                   and fetch each landing page (200, real HTML, not a placeholder or GitHub; Access = private)
  readme           rewrite README.md's and skill/SKILL.md's generated tables from site/data/graph.json
  draft <package>  print a first robot-sdk.toml for a package from what the scanner finds (prune it by hand)
  health           write site/data/health.json: tests on main, lint, types, release vs pin, repo (docs/site-data-schema.md)
    --graph PATH   read this graph.json instead (tools/refresh passes the published one)   --out PATH  write here
  versions         write site/data/versions.json + versions/<id>/: live, latest release (v* tags), gh-pages snapshots
    --data DIR     the data folder to read graph.json/health.json from and write into (default site/data)
  boxes --root DIR [--root DIR …] [--slots FILE.toml] [--out FILE]
                   the black-box map of any folders on this machine, private ones included: every robot-sdk.toml under
                   the roots is a member, linted the same way; never published (tools/sdk_graph/local.py)
"""

from __future__ import annotations

import json
import pathlib
import sys

from . import conformance
from . import declaration as decl
from . import health as health_doc
from . import landing
from . import links as link_check
from . import local
from . import readme
from . import versions as versions_doc
from .graph import OUT, ROOT, SDK, build, sdk_layers, write
from .scan import PackageScan, TypeIndex


def check(online: bool = False) -> int:
    built = build(online=online)
    bad = 0
    for package, result in built.lints.items():
        print(f"{result.status:10} {package}")
        for failure in result.failures:
            print(f"           {package}/{failure}")
        bad += result.status == "fail"
    print("\nconformance (the Linter page lists every rule):")
    for row in (*built.graph["packages"], *built.graph["agents"]):
        state = (row.get("conformance") or {}).get("state", "unknown")
        print(f"{state:10} {row['id']}  [{row.get('category', '?')}{'' if row.get('pinned', True) else ', not pinned'}]")
        for line in conformance.lines(row):
            print(f"           {line}")
        bad += state == "fail"
    if online:
        owners = {p["id"]: p["links"] for p in built.graph["packages"]} | {a["id"]: a["links"] for a in built.graph["agents"]}
        print("\nlinks:")
        for owner, key, url, code, verdict in link_check.check_all(owners):
            print(f"  {verdict:11} {code!s:>4}  {owner}.{key}  {url}")
            bad += verdict == "dead"
    print("\nlanding pages:")
    for package, row in landing_rows(built.graph["packages"], online).items():
        print(f"  {row['state']:8} {package:20} {row['url'] or '-'}")
        print(f"           {row['detail']}")
    return 1 if bad else 0


def landing_rows(packages: list[dict], online: bool, root: pathlib.Path = ROOT) -> dict[str, dict]:
    """Each package's landing check from its own checkout's README (the page itself only when `online`).
    WHY never in the exit code: refresh's hourly run goes red on `check`; the Health page's Landing column is the gate
    (Zach, 2026-11-25: health is only good with a landing page), and a package lacking one is not a broken declaration."""
    def readme(package: str) -> object:
        path = root / package / "README.md"
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else landing.NO_README

    fetch = landing.fetch_page if online else None
    return {p["id"]: landing.landing_check(p.get("links") or {}, fetch, readme(p["id"])) for p in packages}


def option(argv: list[str], flag: str, default: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(argv[argv.index(flag) + 1]).resolve() if flag in argv[:-1] else default


def main(argv: list[str]) -> int:
    command = argv[0] if argv else "build"
    if command == "build":
        built = build()
        write(built)
        graph = built.graph
        print(f"wrote {OUT.relative_to(SDK)}: {len(graph['packages'])} packages, {len(graph['types'])} types, "
              f"{len(graph['uses'])} uses, {len(graph['agents'])} agents")  # fmt: skip
        for package, result in built.lints.items():
            print(f"  {result.status:10} {package}")
        return 0
    if command == "check":
        return check(online="--online" in argv[1:])
    if command == "readme":
        changed = readme.write(SDK, json.loads(OUT.read_text(encoding="utf-8")))
        print("rewrote " + ", ".join(changed) if changed else "README.md and skill/SKILL.md already match graph.json")
        return 0
    if command == "health":
        out = option(argv, "--out", health_doc.OUT)
        doc = health_doc.main(option(argv, "--graph", health_doc.GRAPH), out)
        counts = " · ".join(f"{n} {state}" for state, n in doc["summary"].items())
        print(f"wrote {out}: {len(doc['members'])} members, {counts}")
        for member in doc["members"]:
            cells = "  ".join(f"{c}={member['checks'][c]['state']}" for c in member["checks"])
            print(f"  {member['state']:8} {member['id']:26} {cells}")
        return 0
    if command == "versions":
        data = option(argv, "--data", versions_doc.DATA)
        doc = versions_doc.main(data)
        print(f"wrote {data / 'versions.json'}: {len(doc['versions'])} versions, {len(doc['distributions'])} distributions")
        for version in doc["versions"]:
            print(f"  {version['id']:16} {version['label']:22} {version['summary']}")
        return 0
    if command == "boxes":
        return local.main(argv[1:])
    if command == "draft" and len(argv) == 2:
        package = argv[1]
        rows = PackageScan(ROOT / package, package, TypeIndex(ROOT)).rows()
        layer = sdk_layers(SDK).get(package, "leaf")
        role = "viewer" if layer == "viewers" else "library"
        print(decl.draft(package, rows, role, layer, ""), end="")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
