"""Build reports/robot-sdk-membership-lint-2026-11-30.html: more members, the Core / Dev filter, the linter and its column.

    uv run --no-project --with playwright python /home/bam/robot_sdk/docs/verify_health_lint.py
    python3 /home/bam/robot_sdk/docs/build_membership_lint_report.py

Reads the measurements and screenshots verify_health_lint.py wrote to reports/media/, the rules from
tools/sdk_graph/conformance.py and the members from site/data/graph.json + health.json. Screenshots are referenced from
reports/media/ (gitignored), so the committed page stays text.
"""

from __future__ import annotations

import html
import json
import pathlib
import sys

SDK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SDK))
from tools.sdk_graph import conformance  # noqa: E402

OUT = SDK / "reports" / "robot-sdk-membership-lint-2026-11-30.html"
MEDIA = SDK / "reports" / "media"
esc = html.escape

ADDED = [  # (id, why) — the call, in the order of the pins
    ("robot_bt", "core; already declared itself a leaf (behaviour-tree leaves and subtrees); pinned"),
    ("robot_fleet", "core; already declared itself a leaf (rollouts, model registry, rollback); its empty github/pypi links fixed; pinned"),
    ("robot_skills", "core; reusable robot skills on robot_msgs.control plans; had a boxes-only file, now a full declaration; pinned"),
    ("pidtuna", "core; tuned joint gains from a robot description (Zach 11-12: a leaf, like the controllers); new declaration; pinned"),
    ("robot_dashboards", "core; already declared itself a viewer (stock Rerun dashboards); pinned"),
    ("robot_model_viz", "core; one stock Rerun page per model type, built on robot_msg_viz; new declaration (Zach asked for it by name); pinned"),
    ("data_recorder", "core; flight recorder for robot streams on robot_msgs; new declaration; listed but NOT pinned: PyPI's data-recorder is someone else's project"),
    ("gripper-collision-tuner", "dev; already declared itself a leaf; was invisible because the scanner read only src/ and the repo name has dashes"),
]
EXCLUDED = [
    ("robot_thermal", "a link to robot_thermal_performance (same folder, same remote): already a member"),
    ("robotparts", "a parts catalogue site whose Python package sits in python/, not at the repo root; its place (the planned parts layer between models and leaves) is Zach's call"),
    ("bam_ruckig", "a binding of third-party Ruckig (C++ build); no robot_msgs; its own note says the pick loop does not use it; robot_trajectories is the SDK's trajectory package"),
    ("dataclass_values, dataclass_coverage", "general-purpose dataclass utilities, not robotics (robot_msgs depends on dataclass_values the way it depends on numpy)"),
    ("io-diagnostics", "an app: a host process serving a dashboard (README: GUIs and workbenches use the SDK, they are not in it)"),
    ("deployment-viewer", "a viewer for bam-deployment/1 records, depends on scene-db and the offloaded viser-3d-viewer"),
    ("scene-db", "depends on the dev bench arm-motion-bench and pins mujoco 4.0.1 against the SDK's mujoco 3.11.0; no remote"),
    ("object-database, bam_robot_descriptions, lk_dora_rs", "BAM-specific or part of the bam_ws monorepo, not their own package repos"),
    ("viser-3d-viewer", "offloaded to /archive"),
    ("dev agents with boxes-only files (aruco_*, collision_detection_agent, hyper_rgb, path_planning_agent, …)", "their robot-sdk.toml declares black boxes only, no role: the local boxes map reads them; they are not packages"),
]
FIXES = [  # (repo, sha, what)
    ("robot_models", "35f0dff", "robot-sdk.toml: 17 [[consumes]]/[[produces]] entries the code grew (declaration lint was red)"),
    ("robot_controllers", "661dfbf", "robot-sdk.toml: 2 entries (bench.stack_replay) — the declaration lint the robot_sdk test suite was red on"),
    ("robot_bt", "07ba94b", "robot-sdk.toml: 6 entries (one names robot_bt.preflight, a rename a peer had staged, not yet committed)"),
    ("robot_fleet", "8f5cbdc", "robot-sdk.toml: github/pypi were empty strings → its private repo and its PyPI name; 2 entries"),
    ("robot_dashboards", "5d4c41c", "robot-sdk.toml: 19 entries"),
    ("sim2real", "6ad9f4d", "robot-sdk.toml: 10 entries"),
    ("robot_diagnostics", "524f7d5", "pyproject.toml: the stock extra declares robot-msgs, which _robot_metrics.py imports (tests: 452 passed)"),
    ("robot_model_viz", "81ac36e", "new robot-sdk.toml (viewer, produced types)"),
    ("robot_skills", "50766e0", "robot-sdk.toml: full declaration, boxes kept (local only: no remote)"),
    ("pidtuna", "da60f39", "new robot-sdk.toml, site pidtuna.com (local only: no remote)"),
    ("data_recorder", "3deb8c8", "new robot-sdk.toml (local only: no remote)"),
    ("cad-exporter (cad2robot)", "aad7b86", "ws.toml category = dev (rebased onto 6 newer commits, then pushed)"),
    ("gripper-collision-tuner", "74d6d65", "ws.toml category = dev"),
    ("like_keras_agent", "628db0e", "ws.toml category = dev"),
    ("lk_dora_rs_agent", "32b0663", "ws.toml category = dev"),
    ("robot_sdk_agent", "c8ac088", "ws.toml category = dev"),
    ("robot_sdk_cpp_agent", "085e23b", "ws.toml category = dev"),
    ("trajectory_tracking_agent", "72bdbd4", "ws.toml category = dev"),
]
BEFORE = {
    "declaration": "7 members red: robot_models (17 undeclared uses), robot_controllers (2), robot_bt (6), robot_fleet (2), "
                   "robot_dashboards (19), sim2real (10), gripper-collision-tuner (7 false \"not found\": the scanner read src/ only)",
    "conformance": "first run of the new linter, 25 members: 9 fail (no ws.toml ×7, empty github link, no remote), 6 warn, 10 pass",
}


def img(name: str, alt: str, caption: str) -> str:
    return (f'<figure><img src="media/{name}" alt="{esc(alt)}" loading="lazy"><figcaption>{esc(caption)}</figcaption>'
            f"</figure>")


def main() -> int:
    graph = json.loads((SDK / "site" / "data" / "graph.json").read_text())
    health = json.loads((SDK / "site" / "data" / "health.json").read_text())
    verify = json.loads((MEDIA / "health-lint-verify.json").read_text())
    rows = {p["id"]: p for p in graph["packages"]} | {a["id"]: a for a in graph["agents"]}
    states = [m.get("conformance", {}).get("state") for m in rows.values()]
    after = {s: states.count(s) for s in ("pass", "warn", "fail")}
    decl_fail = [p for p, r in rows.items() if r.get("lint") == "fail"]
    added = "".join(
        f"<tr><td><code>{esc(pid)}</code></td><td>{esc(rows[pid]['category']) if pid in rows else '?'}</td>"
        f"<td>{'yes' if rows.get(pid, {}).get('pinned') else 'no'}</td><td>{esc(rows.get(pid, {}).get('layer', ''))}</td>"
        f"<td>{esc(why)}</td><td>{esc((rows.get(pid, {}).get('conformance') or {}).get('state', ''))}</td></tr>"
        for pid, why in ADDED)  # fmt: skip
    excluded = "".join(f"<tr><td><code>{esc(n)}</code></td><td>{esc(why)}</td></tr>" for n, why in EXCLUDED)
    rules = "".join(
        f"<tr><td><code>{esc(r.id)}</code></td><td class='sev {r.severity}'>{r.severity}</td><td>{esc(', '.join(r.applies))}</td>"
        f"<td><b>{esc(r.title)}</b><br>{esc(r.what)}</td><td>{esc(r.why)}</td><td>{esc(r.fix)}</td>"
        f"<td>{sum(1 for m in rows.values() if any(i['rule'] == r.id for i in (m.get('conformance') or {}).get('issues', [])))}</td></tr>"
        for r in conformance.RULES)  # fmt: skip
    fixes = "".join(f"<tr><td>{esc(repo)}</td><td><code>{sha}</code></td><td>{esc(what)}</td></tr>" for repo, sha, what in FIXES)
    left = "".join(
        f"<tr><td><code>{esc(pid)}</code></td><td>{esc(r['conformance']['state'])}</td><td><ul>"
        + "".join(f"<li><code>{esc(i['rule'])}</code> ({i['severity']}): {esc(i['message'])}</li>" for i in r["conformance"]["issues"])
        + "</ul></td></tr>"
        for pid, r in rows.items() if r.get("conformance", {}).get("issues"))  # fmt: skip
    rows_m = verify["rows"]
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>robot-sdk: members, Core/Dev, Linter</title>
<style>
:root{{--bg:#fff;--ink:#1f2328;--muted:#59636e;--line:#d1d9e0;--card:#f6f8fa;--fail:#cf222e;--warn:#9a6700;--pass:#1a7f37;--accent:#0969da}}
@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{--bg:#0d1117;--ink:#e6edf3;--muted:#9198a1;--line:#3d444d;--card:#151b23;--fail:#f85149;--warn:#d29922;--pass:#3fb950;--accent:#4493f8}}}}
body{{background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,sans-serif;margin:0;padding:24px 16px}}
main{{max-width:1180px;margin:0 auto}} h1{{font-size:28px;margin:0 0 6px}} h2{{margin:34px 0 8px;font-size:21px}}
.lead{{font-size:17px}} .muted{{color:var(--muted)}} code{{font:13px ui-monospace,monospace;background:var(--card);padding:1px 4px;border-radius:4px}}
table{{border-collapse:collapse;width:100%;font-size:13.5px;margin:8px 0}} th,td{{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:var(--card)}} .wrap{{overflow-x:auto}} td ul{{margin:0;padding-left:16px}}
.sev.fail{{color:var(--fail);font-weight:600}} .sev.warn{{color:var(--warn);font-weight:600}}
figure{{margin:12px 0;border:1px solid var(--line);border-radius:8px;overflow:hidden}} figure img{{width:100%;display:block}}
figcaption{{padding:6px 10px;font-size:13px;color:var(--muted);background:var(--card)}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:12px}} @media (max-width:800px){{.grid{{grid-template-columns:1fr}}}}
.kpi{{display:flex;gap:12px;flex-wrap:wrap;margin:12px 0}} .kpi div{{border:1px solid var(--line);border-radius:8px;padding:8px 12px;background:var(--card)}}
.kpi b{{font-size:20px;display:block}}
</style></head><body><main>
<h1>robot-sdk: 8 more members, a Core / Dev filter, and a linter with its own column</h1>
<p class="lead">The Health page now lists <b>{len(graph['packages'])} packages and {len(graph['agents'])} agents</b> (was 16 + 2), each tagged core or dev from its own <code>ws.toml</code>; a Core / Dev / All switch filters the board and the sidebar; a new <b>Lint</b> column shows each member's conformance issues, and a new <b>Linter</b> page explains all {len(conformance.RULES)} rules. Declaration lint: 7 red → {len(decl_fail)} red.</p>
<div class="kpi"><div><b>{rows_m['all']} → {rows_m['core']} / {rows_m['dev']}</b>rows: All → Core / Dev (measured)</div>
<div><b>{verify['sidebar_packages']['all']} → {verify['sidebar_packages']['core']} / {verify['sidebar_packages']['dev']}</b>sidebar packages</div>
<div><b>{verify['lint_cells']}</b>Lint cells rendered</div><div><b>{verify['lint_rules_shown']}/{verify['lint_rules_in_graph']}</b>rules on the Linter page</div>
<div><b>{after['pass']} · {after['warn']} · {after['fail']}</b>lint pass · warn · fail now</div><div><b>{len(verify['errors'])}</b>console errors</div></div>

<h2>The Health page, filtered</h2>
<div class="grid">{img('health-core.png', 'Health board, Core filter', f"Core: {rows_m['core']} rows; the Lint column sits after Tests")}
{img('health-dev.png', 'Health board, Dev filter', f"Dev: {rows_m['dev']} rows (cad2robot, gripper-collision-tuner and the agents); a dev tag beside each dev package")}</div>
{img('health-lint-detail.png', 'A Lint cell opened', f"Clicking a Lint cell opens its issues; each rule id links to that rule on the Linter page ({verify['lint_detail']['member']}: {verify['lint_detail']['issues_listed']} issues)")}
<h2>The Linter page</h2>
{img('linter-page.png', 'Linter page', 'robotsdk.dev/docs/#/lint: every rule with what it checks, why, how to fix, and who breaks it now; generated from graph.json lint_rules')}
<div class="grid">{img('robot-model-viz-page.png', 'robot_model_viz package page', 'robot_model_viz has its own page now (Zach asked for it by name)')}
{img('health-phone-dark.png', 'Health on a phone, dark', f"390 px, dark: the board scrolls inside itself (page overflow {verify['phone_overflow_px']} px)")}</div>

<h2>Packages added</h2>
<div class="wrap"><table><tr><th>package</th><th>category</th><th>pinned</th><th>layer</th><th>why</th><th>lint now</th></tr>{added}</table></div>
<h2>Looked at and left out</h2>
<div class="wrap"><table><tr><th>repo</th><th>why not</th></tr>{excluded}</table></div>
<p class="muted">Not duplicates after all: <code>src/dev/robot_msgs</code>, <code>robot_controllers</code>, <code>sim2real</code>, … are ws.py's hidden compat links to <code>src/core/</code> (so <code>../robot_msgs</code> paths keep resolving), not stale copies; the linter's discovery skips them.</p>

<h2>The lint rules</h2>
<div class="wrap"><table><tr><th>id</th><th>severity</th><th>applies to</th><th>checks</th><th>why</th><th>fix</th><th>breaking now</th></tr>{rules}</table></div>

<h2>Fixes made in the packages' own repos</h2>
<div class="wrap"><table><tr><th>repo</th><th>commit</th><th>what</th></tr>{fixes}</table></div>
<p>Before: {esc(BEFORE['declaration'])}. {esc(BEFORE['conformance'])}.<br>After: declaration lint {len(decl_fail)} red{(' (' + ', '.join(decl_fail) + ')') if decl_fail else ''}; conformance {after['pass']} pass · {after['warn']} warn · {after['fail']} fail.</p>

<h2>What is still not conforming, and why</h2>
<div class="wrap"><table><tr><th>member</th><th>state</th><th>issues</th></tr>{left}</table></div>
<p class="muted">The four <code>github-remote</code> failures are repos with no GitHub repo at all (robot_collision, robot_skills, pidtuna, data_recorder): creating one is Zach's call. Licenses were not added anywhere (licensing is his call), CI workflows were not added (a new red run would make rows worse, not better, until each package's CI is proven), and lazy imports were declared only where the change was one line in a clean repo.</p>
<p class="muted">health.json {esc(health['generated'])} · graph.json {esc(graph['generated'])}</p>
</main></body></html>
"""
    OUT.write_text(page, encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
